<template>
  <section class="local-assistant" :class="{ 'local-assistant--settings': settingsOnly }">
    <header>
      <div>
        <h2 v-if="modelsOnly" id="ollama-model-library">Ollama models</h2>
        <h3 v-else-if="settingsOnly" id="assistant-settings">OK Assistant</h3>
        <h2 v-else>OK Assistant</h2>
        <p v-if="!settingsOnly">Use offline input for simple operations or a local model to draft from your notes.</p>
      </div>
      <button v-if="modelsOnly && capabilities.local_models" type="button" class="usx-btn" :disabled="busy || checking" @click="load">
        <UIcon name="refresh" aria-hidden="true" /> {{ checking ? 'Checking…' : 'Refresh local models' }}
      </button>
      <RouterLink v-if="modelsOnly" class="usx-btn" to="/system?tab=preferences">
        <UIcon name="tune" aria-hidden="true" /> Settings
      </RouterLink>
    </header>
    <p v-if="availability" role="status">{{ availability }}</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="message" role="status">{{ message }}</p>
    <form v-if="settingsOnly && !modelsOnly && capabilities.edit_preferences" @submit.prevent="saveSettings">
      <label class="assistant-settings-field">Chat mode
        <USelectChevron>
          <select v-model="preferences.chat_mode" :disabled="saving">
            <option value="offline">Offline input</option>
            <option v-if="capabilities.local_models" value="ollama">Local model</option>
          </select>
        </USelectChevron>
      </label>
      <label class="assistant-checkbox">
        <input v-model="preferences.verbose" type="checkbox" :disabled="saving" />
        Explain offline replies in chat and Terminal
      </label>
      <label v-if="capabilities.local_models" class="assistant-settings-field">Preferred local model
        <USelectChevron>
          <select v-model="preferences.model" :disabled="saving || checking">
            <option value="">Automatically match the task</option>
            <option v-if="preferences.model && !chatModels.some(item => item.name === preferences.model)" :value="preferences.model">{{ preferences.model }} (unavailable)</option>
            <option v-for="item in chatModels" :key="item.name" :value="item.name">{{ item.name }}</option>
          </select>
        </USelectChevron>
      </label>
      <button type="submit" class="usx-btn" :disabled="saving">
        <UIcon name="save" aria-hidden="true" /> Save profile settings
      </button>
    </form>
    <RouterLink v-if="!settingsOnly" class="usx-btn" to="/system?tab=preferences#assistant-settings">
      <UIcon name="settings" aria-hidden="true" /> Assistant settings
    </RouterLink>
    <form v-if="!settingsOnly && capabilities.local_models" @submit.prevent="run" :aria-busy="busy">
      <div class="assistant-options">
        <label>What are we working on?
          <select v-model="purpose" :disabled="busy">
            <option v-for="activity in activities" :key="activity.id" :value="activity.id">{{ activity.label }}</option>
          </select>
        </label>
        <label>How should I choose a local model?
          <select v-model="modelOverride" :disabled="busy || checking || !online || !chatModels.length">
            <option value="">Automatically match the task</option>
            <option v-for="item in rankedModels" :key="item.name" :value="item.name">{{ modelStrength(item) }} · {{ item.name }}</option>
          </select>
        </label>
      </div>
      <p v-if="model">
        {{ model }} will review the material you provide, draft, and review its answer.
      </p>
      <RouterLink class="usx-btn assistant-skill" :to="{ path: '/workflow', query: { tab: 'skills', skill: activitySkill.id } }">
        <UIcon name="extension" aria-hidden="true" />{{ activitySkill.label }}
      </RouterLink>
      <label>What would you like me to do?
        <input v-model="goal" maxlength="1000" placeholder="What would you like to make or review?" required />
      </label>
      <label>Notes and sources (optional)
        <textarea v-model="material" maxlength="12000" rows="3" placeholder="Paste excerpts or notes for the assistant to use." />
      </label>
      <button type="submit" class="usx-btn usx-btn--primary" :disabled="!canRun">
        <UIcon name="auto_awesome" aria-hidden="true" /> {{ busy ? 'Working…' : 'Create draft' }}
      </button>
    </form>
    <section v-if="result"><h3>Draft</h3><pre>{{ result.content }}</pre><button class="usx-btn" @click="download"><UIcon name="download" />Save Markdown copy</button><details><summary>Roundtable notes</summary><article v-for="output in result.outputs" :key="output.role"><h4>{{ output.name }}</h4><pre>{{ output.content }}</pre></article></details><p>Save accepted work in your Vault or Shared layer. Global Knowledge remains unchanged.</p></section>
    <p v-if="modelsOnly && capabilities.local_models && checking" role="status">Checking installed models…</p>
    <section v-if="modelsOnly && capabilities.local_models && online" class="model-library-section" aria-labelledby="installed-ollama-models">
      <h3 id="installed-ollama-models">Installed models · {{ models.length }}</h3>
      <p v-if="!models.length && !checking">No Ollama models are installed.</p>
      <ul v-if="models.length" class="model-grid" role="list">
        <li v-for="item in models" :id="`ollama-model-${item.name}`" :key="item.name" class="model-card" tabindex="-1">
          <h4>{{ item.name }}</h4>
          <p>{{ modelDescription(item) }}</p>
          <p>{{ item.running === true ? 'Loaded in Ollama' : item.running === false ? 'Installed · not loaded' : 'Runtime status unknown' }} · {{ healthLabel(item.health) }}</p>
          <p>{{ fitsMemory(item) }}<template v-if="item.calls"> · {{ item.calls }} calls</template><template v-if="item.last_used"> · last used {{ new Date(item.last_used).toLocaleDateString() }}</template></p>
          <p v-if="blockersFor(item).length" role="alert">Removal blocked: {{ blockersFor(item).join(" ") }}</p>
          <small v-if="item.modified_at">Last changed locally {{ new Date(item.modified_at).toLocaleDateString() }}</small>
          <div class="model-actions">
            <button v-if="item.local_chat && capabilities.edit_preferences" type="button" class="usx-btn model-action"
              :disabled="busy || saving || !online || isEnabledModel(item.name)"
              :title="isEnabledModel(item.name) ? 'Enabled for chat' : 'Enable for chat'"
              :aria-label="isEnabledModel(item.name) ? `${item.name} is enabled for chat` : `Enable ${item.name} for chat`"
              @click="enableModel(item.name)">
              <UIcon :name="isEnabledModel(item.name) ? 'check' : 'chat'" aria-hidden="true" />
            </button>
            <button v-if="capabilities.manage_models && officialModelReference(item.name)" type="button" class="usx-btn model-action"
              :disabled="busy || !online" title="Check for an update" :aria-label="`Check for an update to ${item.name}`" @click="pull(item.name)">
              <UIcon name="update" aria-hidden="true" />
            </button>
            <button v-if="capabilities.manage_models" type="button" class="usx-btn model-action"
              :disabled="busy || saving || !online || blockersFor(item).length > 0"
              :title="blockersFor(item).length ? blockersFor(item).join(' ') : 'Remove model'"
              :aria-label="blockersFor(item).length ? `Cannot remove ${item.name}: ${blockersFor(item).join(' ')}` : `Remove ${item.name}`" @click="removeModel(item.name)">
              <UIcon name="delete" aria-hidden="true" />
            </button>
          </div>
        </li>
      </ul>
    </section>
    <section v-if="activeDownload" class="model-library-section" aria-labelledby="active-downloads">
      <h3 id="active-downloads">Downloading · {{ activeDownload.model_ref }}</h3>
      <p>{{ activeDownload.state }} · {{ activeDownload.progress_pct }}%</p>
      <div class="model-actions">
        <button v-if="capabilities.manage_models" type="button" class="usx-btn" @click="cancelDownload(activeDownload)">
          <UIcon name="cancel" aria-hidden="true" /> Cancel
        </button>
      </div>
      <p>Downloads are durable jobs recorded by uCore; Ollama resumes partial files server-side. Leaving this panel does not stop the job.</p>
    </section>
    <section v-if="modelsOnly && capabilities.manage_models" class="model-library-section" aria-labelledby="available-ollama-models">
      <h3 id="available-ollama-models">Available to download</h3>
      <p v-if="!availableModels.length">No reviewed packs are waiting to download.</p>
      <ul v-else class="model-grid" role="list">
        <li v-for="item in availableModels" :key="item.model_ref" class="model-card">
          <h4>{{ item.name }}</h4>
          <p>Reviewed pack · {{ item.model_ref }}<template v-if="item.disk_bytes"> · {{ (item.disk_bytes / 1e9).toFixed(1) }} GB download</template></p>
          <div class="model-actions">
            <button type="button" class="usx-btn" :disabled="busy || checking || !online"
              :aria-label="`Download ${item.model_ref}`" @click="pull(item.model_ref, item.id)">
              <UIcon name="download" aria-hidden="true" /> Download
            </button>
            <a class="usx-btn model-action" :href="`https://ollama.com/library/${item.model_ref.split(':')[0]}`"
              target="_blank" rel="noopener noreferrer" title="View Ollama listing" :aria-label="`View Ollama listing for ${item.model_ref}`">
              <UIcon name="open_in_new" aria-hidden="true" />
            </a>
          </div>
        </li>
      </ul>
    </section>
    <details v-if="modelsOnly && capabilities.manage_models"><summary>Download another model by tag (unreviewed)</summary><p>Reviewed application packs are listed above when the Wizard has seeded them. This by-tag path is explicitly unreviewed: downloading does not make it a reviewed uDOS pack.</p><a href="https://ollama.com/library" target="_blank" rel="noopener noreferrer">Browse the official library</a>
      <button type="button" class="usx-btn" :disabled="importingLibrary" @click="importLibrary">{{ importingLibrary ? 'Importing…' : 'Import library as a feed' }}</button>
      <RouterLink class="usx-btn" to="/snackbar?tab=feeds&amp;source=ollama-library">Open Ollama Library feed</RouterLink><label for="model-reference">Official model reference</label><input id="model-reference" v-model="downloadModel" placeholder="model:tag" /><button class="usx-btn" :disabled="busy||!online||!downloadModel.trim()" @click="pull(downloadModel)">Download selected model</button><p>Check its licence, download size and device requirements first. Existing models are not deleted. The download runs as a durable background job — you can leave this panel and progress survives a refresh.</p></details>
  </section>
</template>
<script setup lang="ts">
import {computed,ref,watch} from 'vue';
import { useRoute } from 'vue-router';
import {UCORE_BASE} from '../../../api/base';
import { useIdentityStore } from '../../../stores/identity';
import UIcon from '../../../skills/atoms/UIcon.vue';
import USelectChevron from '../../../skills/atoms/USelectChevron.vue';
const props = defineProps<{ settingsOnly?: boolean; modelsOnly?: boolean }>();

interface LocalModel {
  name: string;
  size: number;
  local_chat: boolean;
  coding_focused: boolean;
  modified_at?: string;
  running?: boolean | null;
  health?: "verified" | "unavailable" | "unknown";
  details?: { family?: string; parameter_size?: string; quantization_level?: string };
  calls?: number;
  last_used?: string | null;
  digest?: string;
  context_length?: number | null;
  blockers?: string[];
}
interface ReviewedPack {
  id: string;
  name: string;
  model_ref: string;
  expected_digest?: string | null;
  disk_bytes?: number;
  memory_bytes?: number | null;
  review_status?: string;
}
interface DownloadJob {
  id: string;
  job_id?: string;
  model_ref: string;
  state: string;
  progress_pct: number;
  error?: string | null;
}
const activities = [
  { id: "project", label: "Organize a project", skill: { id: "workflow_audit", label: "Workflow Audit" } },
  { id: "creative", label: "Tell a story", skill: { id: "attach_context", label: "Attach Context" } },
  { id: "knowledge", label: "Organize my notes", skill: { id: "vault_discovery", label: "Vault Discovery" } },
  { id: "research", label: "Research a topic", skill: { id: "ask_vault", label: "Ask Vault" } },
  { id: "processing", label: "Transform text or Markdown", skill: { id: "attach_context", label: "Attach Context" } },
  { id: "ucode", label: "Write uCode", skill: { id: "workflow_audit", label: "Workflow Audit" } },
];
const models=ref<LocalModel[]>([]),online=ref(false),busy=ref(false),error=ref(''),message=ref(''),purpose=ref('project'),goal=ref(''),material=ref(''),downloadModel=ref(''),result=ref<any>(null);
const importingLibrary = ref(false);
const route = useRoute();
watch(() => [route.query.purpose, route.query.goal], ([requestedPurpose, requestedGoal]) => {
  if (typeof requestedPurpose === "string" && activities.some(item => item.id === requestedPurpose)) {
    purpose.value = requestedPurpose;
    if (typeof requestedGoal === "string") goal.value = requestedGoal.slice(0, 1000);
  }
}, { immediate: true });
const requestedModel = computed(() =>
  props.modelsOnly && typeof route.query.model === "string" &&
  models.value.some(item => item.name === route.query.model) ? route.query.model : "",
);
watch(requestedModel, name => {
  if (!name) return;
  const card = document.getElementById(`ollama-model-${name}`);
  card?.focus();
}, { flush: "post" });
const identity = useIdentityStore();
const capabilities = ref({ edit_preferences: false, local_models: false, manage_models: false });
const preferences = ref({ chat_mode: "offline", verbose: false, model: "" });
const modelOverride = ref("");
const saving = ref(false);
const checking = ref(false);
const availability = ref("");
let profileRevision = 0;

watch(() => identity.activeProfileId, async () => {
  const revision = ++profileRevision;
  capabilities.value = { edit_preferences: false, local_models: false, manage_models: false };
  models.value = [];
  online.value = false;
  checking.value = false;
  saving.value = false;
  busy.value = false;
  availability.value = "";
  result.value = null;
  error.value = "";
  message.value = "";
  goal.value = typeof route.query.goal === "string" ? route.query.goal.slice(0, 1000) : "";
  material.value = "";
  downloadModel.value = "";
  try {
    const response = await fetch(`${UCORE_BASE}/api/assistant/settings`, { signal: AbortSignal.timeout(8000) });
    if (revision !== profileRevision) return;
    if (response.status === 401) {
      availability.value = "Choose a local profile to use OK Assistant.";
      return;
    }
    if (!response.ok) throw new Error("OK Assistant settings are unavailable.");
    const data = await response.json();
    if (revision !== profileRevision) return;
    preferences.value = data.preferences;
    capabilities.value = data.capabilities;
    modelOverride.value = data.preferences.model;
    if (capabilities.value.local_models) await load();
  } catch {
    if (revision === profileRevision) availability.value = "OK Assistant settings are unavailable.";
  }
}, { immediate: true });

async function saveSettings() {
  const revision = profileRevision;
  saving.value = true;
  error.value = "";
  message.value = "";
  try {
    const response = await fetch(`${UCORE_BASE}/api/assistant/settings`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(preferences.value),
      signal: AbortSignal.timeout(8000),
    });
    if (!response.ok) throw new Error(await response.text());
    const data = await response.json();
    if (revision !== profileRevision) return;
    preferences.value = data.preferences;
    modelOverride.value = data.preferences.model;
    message.value = "Saved to your profile.";
  } catch (exc) {
    if (revision === profileRevision) error.value = exc instanceof Error ? exc.message : "Settings could not be saved.";
  } finally {
    if (revision === profileRevision) saving.value = false;
  }
}
// Reviewed offline packs come from the catalogue via the unified inventory
// (`library`); there is deliberately no embedded shopping list here (D1).
const packs = ref<ReviewedPack[]>([]);
const downloadJobs = ref<DownloadJob[]>([]);
const hostMemoryBytes = ref<number | null>(null);
const availableModels = computed(() =>
  packs.value.filter(item => !models.value.some(installed => installed.name === item.model_ref)),
);
const activeDownload = computed(() =>
  downloadJobs.value.find(job => ["queued", "pulling", "verifying"].includes(job.state)) || null,
);

function isEnabledModel(name: string) {
  return preferences.value.model === name && preferences.value.chat_mode === "ollama";
}

const chatModels=computed(()=>models.value.filter(item=>item.local_chat));
const activitySkill = computed(() => (activities.find(activity => activity.id === purpose.value) ?? activities[0]).skill);
const rankedModels = computed(() => {
  const coding = purpose.value === "ucode";
  return [...chatModels.value].sort((a, b) => Number(b.coding_focused === coding) - Number(a.coding_focused === coding));
});
const model = computed(() =>
  chatModels.value.some(item => item.name === modelOverride.value)
    ? modelOverride.value : rankedModels.value[0]?.name || "",
);

function modelStrength(item: LocalModel) {
  return item.coding_focused ? "Code and structured text" : "Writing, research, and organization";
}

function modelDescription(item: LocalModel) {
  return [
    item.local_chat ? (item.coding_focused ? "Coding chat" : "General chat") : "Outside local chat",
    item.details?.family,
    item.details?.parameter_size,
    item.details?.quantization_level,
    Number.isFinite(item.size) ? `${(item.size / 1e9).toFixed(2)} GB` : "",
  ].filter(Boolean).join(" · ");
}

function officialModelReference(name: string) {
  return /^[a-z0-9][a-z0-9._-]{0,79}:[a-z0-9][a-z0-9._-]{0,79}$/.test(name) && !name.includes("cloud");
}

const canRun = computed(() => !busy.value && !checking.value && online.value && Boolean(model.value && goal.value.trim()));

async function load() {
  const revision = profileRevision;
  checking.value = true;
  availability.value = "";
  try {
    const response = await fetch(`${UCORE_BASE}/api/assistant/library${props.settingsOnly ? "?runtime=1" : ""}`, { signal: AbortSignal.timeout(15000) });
    const data = await response.json().catch(() => null);
    if (revision !== profileRevision) return;
    online.value = response.ok && data?.online === true;
    models.value = online.value && Array.isArray(data.models) ? data.models : [];
    packs.value = online.value && Array.isArray(data.library) ? data.library : [];
    hostMemoryBytes.value = typeof data?.host_memory_bytes === "number" ? data.host_memory_bytes : null;
    await loadDownloadJobs();
    if (activeDownload.value) void pollDownload(activeDownload.value.id || activeDownload.value.job_id || "");
    if (!online.value) {
      availability.value = response.status === 401
        ? "Choose a local profile to use OK Assistant."
        : response.status === 503 && data?.online === false
          ? "Ollama is unavailable. Open Server to check the service."
          : "OK Assistant could not reach the uCore assistant service.";
      return;
    }
    if (!chatModels.value.length) availability.value = "Install a chat model to create drafts.";
  } catch {
    if (revision !== profileRevision) return;
    online.value = false;
    availability.value = "OK Assistant could not reach uCore. Check the backend and try again.";
  } finally {
    if (revision === profileRevision) checking.value = false;
  }
}

function healthLabel(health: LocalModel["health"]) {
  if (health === "verified") return "Model metadata verified";
  if (health === "unavailable") return "Model check failed";
  return "Model health unknown";
}

async function enableModel(name: string) {
  const revision = profileRevision;
  const previous = { ...preferences.value };
  preferences.value = { ...previous, model: name, chat_mode: "ollama" };
  await saveSettings();
  if (revision === profileRevision && error.value) preferences.value = previous;
}

async function removeModel(name: string) {
  const item = models.value.find(m => m.name === name);
  const impact = item && blockersFor(item).length
    ? ` Removal is currently blocked: ${blockersFor(item).join(" ")}`
    : " This cannot be undone without downloading it again.";
  if (!window.confirm(`Remove ${name} from Ollama on this Mac?${impact}`)) return;
  const revision = profileRevision;
  busy.value = true;
  error.value = "";
  message.value = "";
  try {
    const response = await fetch(`${UCORE_BASE}/api/assistant/models`, {
      method: "DELETE",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model: name, confirm: true }),
    });
    if (!response.ok) throw new Error(await response.text());
    if (revision !== profileRevision) return;
    if (preferences.value.model === name) {
      preferences.value = { ...preferences.value, model: "", chat_mode: "offline" };
      modelOverride.value = "";
    }
    await load();
    if (revision === profileRevision) message.value = `${name} was removed.`;
  } catch (exc) {
    if (revision === profileRevision) error.value = exc instanceof Error ? exc.message : "Model removal failed.";
  } finally {
    if (revision === profileRevision) busy.value = false;
  }
}

async function importLibrary() {
  importingLibrary.value = true;
  error.value = "";
  message.value = "";
  try {
    const response = await fetch(`${UCORE_BASE}/api/feed/sources/ollama-library/sync`, { method: "POST" });
    if (!response.ok) throw new Error("Could not import the Ollama Library feed.");
    const data = await response.json();
    message.value = `Imported ${data.imported} listings into the Ollama Library feed.`;
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : "Library import failed.";
  } finally {
    importingLibrary.value = false;
  }
}

async function run() {
  if (!canRun.value) return;
  const revision = profileRevision;
  busy.value = true;
  error.value = "";
  message.value = "Ollama is preparing your draft…";
  try {
    const response = await fetch(`${UCORE_BASE}/api/assistant/roundtable`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ goal: goal.value.trim(), material: material.value, model: modelOverride.value === model.value ? modelOverride.value : "", purpose: purpose.value }),
    });
    if (!response.ok) throw new Error((await response.text()).slice(0, 240));
    const draft = await response.json();
    if (revision !== profileRevision) return;
    result.value = draft;
    message.value = "Draft ready to review.";
  } catch (exc) {
    if (revision !== profileRevision) return;
    message.value = "";
    error.value = exc instanceof Error ? exc.message : "Draft unavailable.";
  } finally {
    if (revision === profileRevision) busy.value = false;
  }
}
async function loadDownloadJobs() {
  try {
    const response = await fetch(`${UCORE_BASE}/api/assistant/models/pull?active=1`, { signal: AbortSignal.timeout(8000) });
    if (!response.ok) return;
    const data = await response.json();
    downloadJobs.value = Array.isArray(data.jobs) ? data.jobs : [];
  } catch { /* jobs are durable server-side; a failed refresh just shows none */ }
}

async function pollDownload(jobId: string) {
  if (!jobId) return;
  let delay = 1000;
  for (let attempt = 0; attempt < 600; attempt++) {
    try {
      const response = await fetch(`${UCORE_BASE}/api/assistant/models/pull/${jobId}`, { signal: AbortSignal.timeout(8000) });
      if (!response.ok) return;
      const job = await response.json() as DownloadJob;
      downloadJobs.value = [job, ...downloadJobs.value.filter(j => (j.id || j.job_id) !== jobId)];
      message.value = `${job.model_ref}: ${job.state}` + (job.progress_pct ? ` · ${job.progress_pct}%` : "");
      if (["completed", "failed", "cancelled"].includes(job.state)) {
        if (job.state === "completed") { await load(); message.value = "Model downloaded. You can now select it as your preferred local model."; }
        else if (job.error) error.value = job.error;
        return;
      }
      delay = Math.min(delay * 1.5, 10000);
    } catch { /* keep polling; the job survives navigation and refresh */ }
    await new Promise(resolve => setTimeout(resolve, delay));
  }
}

async function pull(reference: string, packId?: string) {
  const name = reference.trim();
  if (!officialModelReference(name)) { error.value = "Enter a tagged model from the Ollama library."; return; }
  if (!window.confirm(`Download ${name} from the official Ollama library? This uses internet data and local disk space. Review its licence and requirements first. The download continues in the background even if you leave this panel.`)) return;
  busy.value = true; error.value = ""; message.value = "Starting download…";
  try {
    const response = await fetch(`${UCORE_BASE}/api/assistant/models/pull`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model: name, confirm: true, ...(packId ? { pack_id: packId } : {}) }),
    });
    if (!response.ok) throw Error((await response.text()).slice(0, 240));
    const job = await response.json() as DownloadJob;
    const jobId = job.job_id || job.id;
    downloadJobs.value = [job, ...downloadJobs.value];
    message.value = `Downloading ${name}…`;
    void pollDownload(jobId);
  } catch (e) {
    error.value = e instanceof Error ? e.message : "Download failed";
  } finally { busy.value = false; }
}

async function cancelDownload(job: DownloadJob) {
  const jobId = job.id || job.job_id || "";
  if (!jobId) return;
  try {
    await fetch(`${UCORE_BASE}/api/assistant/models/pull/${jobId}/cancel`, { method: "POST" });
    await loadDownloadJobs();
  } catch { /* refresh on next load */ }
}

function fitsMemory(item: LocalModel): string {
  if (hostMemoryBytes.value === null || !Number.isFinite(item.size)) return "Memory unknown";
  return (item.size + 512 * 1024 * 1024) <= hostMemoryBytes.value ? "Fits host memory" : "Larger than host memory (Ollama will page)";
}

function blockersFor(item: LocalModel): string[] {
  return Array.isArray(item.blockers) ? item.blockers : [];
}
function download(){const url=URL.createObjectURL(new Blob([result.value.content],{type:'text/markdown'}));const link=document.createElement('a');link.href=url;link.download=purpose.value==='ucode'?'ucode-draft.md':'roundtable-draft.md';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
</script>
<style scoped>
.local-assistant form .assistant-checkbox { display: flex; align-items: center; gap: 8px; }
.assistant-checkbox input { width: auto; height: auto; }
.local-assistant{display:grid;gap:16px;text-align:left;max-width:64rem;margin:auto}.local-assistant header{display:flex;align-items:center;gap:12px;flex-wrap:wrap}.local-assistant header>div{flex:1}.local-assistant h2,.local-assistant h3,.local-assistant h4,.local-assistant p{margin:0 0 8px}.local-assistant p{font-size:var(--usx-font-size-sm);color:var(--usx-color-on-surface-muted)}form{display:grid;gap:8px}label{margin:0}input,select,textarea{box-sizing:border-box;width:100%;font:inherit;padding:8px;border:1px solid var(--usx-color-border);border-radius:var(--usx-radius-sm);background:var(--usx-color-surface);color:inherit;box-shadow:none}input,select{height:36px}.usx-btn{display:inline-flex;align-items:center;gap:6px;width:fit-content;min-height:32px;padding:4px 10px;margin:0}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;line-height:1.6}article{display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;padding:8px 0;border-bottom:1px solid var(--usx-color-border)}details{padding:12px 0;border-top:1px solid var(--usx-color-border)}summary{cursor:pointer;margin-bottom:8px}[role=alert]{color:var(--usx-color-danger)}
.local-assistant--settings { padding-inline: 0; }
header h2 { font-size: var(--usx-font-size-xl); }
.local-assistant header > div { min-width: 12rem; }
.assistant-options { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 15rem), 1fr)); gap: 8px; }
.model-actions { display: flex; flex-wrap: wrap; gap: var(--usx-spacing-sm); }
.model-library-section {
  padding: 0;
  margin: 0;
  border: 0;
  background: transparent;
}
.model-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 17rem), 1fr));
  gap: var(--usx-spacing-md);
  padding: 0;
  margin: var(--usx-spacing-sm) 0 0;
  list-style: none;
}
.model-card {
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-xs);
  min-width: 0;
  padding: var(--usx-spacing-md);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-lg);
  background: var(--usx-color-surface);
  overflow-wrap: anywhere;
}
.local-assistant .model-card :is(h4, p) { margin: 0; }
.model-card .model-actions { padding-top: var(--usx-spacing-xs); margin-top: auto; }
.model-card .model-action { justify-content: center; min-width: 36px; padding-inline: 6px; }
.local-assistant form label { display: grid; gap: 4px; min-width: 0; font-size: var(--usx-font-size-sm); }
.local-assistant form :is(input, select, textarea) { margin: 0; min-width: 0; }
.model-card[tabindex="-1"] { scroll-margin-block-start: var(--usx-spacing-lg); }
.local-assistant form textarea { resize: vertical; }
@media (max-width: 420px) {
  .assistant-options { grid-template-columns: minmax(0, 1fr); }
}
</style>
