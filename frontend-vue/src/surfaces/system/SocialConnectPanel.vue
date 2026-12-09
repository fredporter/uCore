<template>
  <section class="social-connect" aria-labelledby="social-title">
    <header>
      <h2 id="social-title">Socials workspaces</h2>
      <p>Manage the Cloudflare deployments you use to schedule and publish posts.</p>
    </header>

    <div class="social-field">
      <label for="social-workspace">Workspace</label>
      <div class="social-actions">
        <div class="social-picker">
          <select id="social-workspace" v-model="selectedName" :disabled="busy || loading">
            <option v-if="!legacyUrl && !workspaces.length" value="">No workspaces yet</option>
            <option v-if="legacyUrl" value="">fred-porter</option>
            <option v-for="workspace in workspaces" :key="workspace.name" :value="workspace.name">
              {{ workspace.name }}
            </option>
          </select>
          <UIcon class="social-picker-chevron" name="expand_more" aria-hidden="true" />
        </div>
        <a v-if="openUrl" class="usx-btn usx-btn--primary" :href="openUrl" target="_blank" rel="noopener noreferrer">
          <UIcon name="open_in_new" /> Open workspace
        </a>
        <button class="usx-btn" type="button" :disabled="busy || loading" @click="showCreate = !showCreate">
          <UIcon :name="showCreate ? 'close' : 'add'" /> {{ showCreate ? "Close setup" : "Add workspace" }}
        </button>
        <button class="usx-btn" type="button" :disabled="busy || loading" @click="refresh()">
          <UIcon name="refresh" /> Refresh
        </button>
      </div>
    </div>

    <p v-if="loading" role="status">Loading workspaces…</p>
    <p v-if="error" role="alert" class="social-error">{{ error }}</p>
    <p v-if="notice" role="status">{{ notice }}</p>

    <form v-if="showCreate" class="social-panel" @submit.prevent="create">
      <h3>Add a workspace</h3>
      <label class="social-field">
        Workspace name
        <input v-model.trim="newName" autocomplete="off" maxlength="32"
          pattern="[a-z][a-z0-9]*(?:-[a-z0-9]+)*" placeholder="studio" required :disabled="busy" />
        <small>Start with a lowercase letter. Use lowercase letters, digits and single hyphens.</small>
      </label>
      <label class="social-field">
        Cloudflare Account ID
        <input v-model.trim="accountId" autocomplete="off" maxlength="32"
          pattern="[0-9a-f]{32}" required :disabled="busy" />
      </label>
      <div class="social-actions">
        <button class="usx-btn usx-btn--primary" :disabled="busy">
          <UIcon name="add" /> Create configuration
        </button>
      </div>
    </form>

    <template v-if="selected">
      <form class="social-panel" @submit.prevent="run('settings', { url, profile })">
        <h3>Cloudflare connection</h3>
        <dl class="social-details">
          <dt>Worker</dt><dd>{{ selected.worker }}</dd>
          <dt>Account ID</dt><dd>{{ selected.account_id }}</dd>
        </dl>
        <label class="social-field">
          Wrangler profile (optional)
          <input v-model.trim="profile" autocomplete="off" maxlength="64"
            pattern="[A-Za-z0-9][A-Za-z0-9_\\-]{0,63}" :disabled="busy" />
        </label>
        <label class="social-field">
          Workspace URL
          <input v-model.trim="url" type="url" placeholder="https://usocialfeed-studio.example.workers.dev" :disabled="busy" />
        </label>
        <div class="social-actions">
          <button class="usx-btn" :disabled="busy || (url === selected.url && profile === selected.profile)">
            <UIcon name="save" /> Save connection
          </button>
        </div>
      </form>

      <section class="social-panel" aria-labelledby="social-deploy">
        <h3 id="social-deploy">Deployment</h3>
        <p>Sign in to Wrangler and enable R2 in the target account. Deploy the Worker, apply the database migrations, then push the workspace secrets.</p>
        <div class="social-actions">
          <button class="usx-btn" type="button" :disabled="busy" @click="run('validate')">
            <UIcon name="check_circle" /> Validate configuration
          </button>
          <button class="usx-btn usx-btn--primary" type="button" :disabled="busy" @click="deploy">
            <UIcon name="cloud_upload" /> Deploy to Cloudflare
          </button>
          <button class="usx-btn" type="button" :disabled="busy" @click="run('migrate')">
            <UIcon name="database" /> Apply database migrations
          </button>
        </div>
      </section>

      <section class="social-panel" aria-labelledby="social-secrets">
        <h3 id="social-secrets">Workspace secrets</h3>
        <p v-if="selected.has_key">The workspace encryption key is saved in uCore. Push it before opening a new instance to claim it.</p>
        <form v-else class="social-key-form" @submit.prevent="saveKey">
          <label class="social-field">
            Encryption key
            <input v-model.trim="key" :type="showKey ? 'text' : 'password'" autocomplete="off"
              pattern="[0-9a-fA-F]{64}" maxlength="64" required :disabled="busy" />
            <small>Keep a copy of the 64-character key. You’ll need it to claim this instance.</small>
          </label>
          <div class="social-actions">
            <button class="usx-btn" type="button" :disabled="busy" @click="generateKey">
              <UIcon name="key" /> Generate key
            </button>
            <button class="usx-btn" type="button" :disabled="busy || !key" @click="showKey = !showKey">
              <UIcon :name="showKey ? 'visibility_off' : 'visibility'" /> {{ showKey ? "Hide key" : "Show key" }}
            </button>
            <button class="usx-btn" :disabled="busy || !key"><UIcon name="save" /> Save key</button>
          </div>
        </form>
        <div class="social-actions" v-if="selected.has_key">
          <button class="usx-btn" type="button" :disabled="busy" @click="run('push-secrets')">
            <UIcon name="key" /> Push workspace secrets
          </button>
        </div>
      </section>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { UCORE_BASE } from "../../api/base";
import { fetchUiHubCards } from "../../api/uiHubCards";
import UIcon from "../../skills/atoms/UIcon.vue";

interface SocialWorkspace {
  name: string;
  account_id: string;
  worker: string;
  url: string;
  profile: string;
  has_key: boolean;
}

const selectionKey = "ucore.socials.selected-workspace";
const workspaceApi = `${UCORE_BASE}/api/system/social/workspaces`;
const workspaces = ref<SocialWorkspace[]>([]);
const legacyUrl = ref("");
const selectedName = ref(localStorage.getItem(selectionKey) ?? "");
const selected = computed(() => workspaces.value.find((workspace) => workspace.name === selectedName.value));
const openUrl = computed(() => selected.value ? selected.value.url : legacyUrl.value);
const loading = ref(true);
const busy = ref(false);
const error = ref("");
const notice = ref("");
const showCreate = ref(false);
const newName = ref("");
const accountId = ref("");
const url = ref("");
const profile = ref("");
const key = ref("");
const showKey = ref(false);

watch(selectedName, (name) => {
  localStorage.setItem(selectionKey, name);
  error.value = "";
  notice.value = "";
  key.value = "";
  showKey.value = false;
});
watch([selectedName, () => selected.value?.url, () => selected.value?.profile], ([, currentUrl, currentProfile]) => {
  url.value = currentUrl ?? "";
  profile.value = currentProfile ?? "";
});
watch(() => selected.value?.has_key, (hasKey) => {
  if (hasKey) {
    key.value = "";
    showKey.value = false;
  }
});

async function request<T>(path = "", body?: Record<string, string>): Promise<T> {
  const response = await fetch(workspaceApi + path, body === undefined ? undefined : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw new Error((await response.text()).slice(0, 400));
  return response.json();
}

async function refresh() {
  loading.value = true;
  error.value = "";
  try {
    const [report, result] = await Promise.allSettled([
      fetchUiHubCards(true),
      request<{ workspaces: SocialWorkspace[] }>(),
    ]);
    if (report.status === "fulfilled") {
      legacyUrl.value = report.value.cards.find((card) => card.id === "udos-social")?.target ?? "";
    }
    if (result.status === "rejected") throw result.reason;
    workspaces.value = result.value.workspaces;
    if (!selected.value) selectedName.value = legacyUrl.value ? "" : workspaces.value[0]?.name ?? "";
    if (!legacyUrl.value && !workspaces.value.length) showCreate.value = true;
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : "Could not load Socials workspaces.";
  } finally {
    loading.value = false;
  }
}

async function execute(message: string, work: () => Promise<void>, success: string) {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  notice.value = message;
  try {
    await work();
    notice.value = success;
  } catch (failure) {
    notice.value = "";
    error.value = failure instanceof Error ? failure.message : "The workspace operation failed.";
  } finally {
    busy.value = false;
  }
}

async function create() {
  await execute("Creating workspace…", async () => {
    const workspace = await request<SocialWorkspace>("", { name: newName.value, account_id: accountId.value });
    workspaces.value = [...workspaces.value, workspace].sort((a, b) => a.name.localeCompare(b.name));
    selectedName.value = workspace.name;
    showCreate.value = false;
    newName.value = "";
    accountId.value = "";
  }, "Workspace created.");
}

const messages = {
  settings: ["Saving connection…", "Connection saved."],
  validate: ["Validating configuration…", "Configuration validated."],
  deploy: ["Deploying to Cloudflare…", "Deployment completed. Apply database migrations and push secrets for a new instance."],
  migrate: ["Applying database migrations…", "Database migrations completed."],
  "save-key": ["Saving encryption key…", "Encryption key saved."],
  "push-secrets": ["Pushing workspace secrets…", "Workspace secrets pushed."],
} as const;

async function run(action: keyof typeof messages, body: Record<string, string> = {}) {
  const name = selected.value?.name;
  if (!name) return;
  const [pending, success] = messages[action];
  await execute(pending, async () => {
    const workspace = await request<SocialWorkspace>(`/${name}/${action}`, body);
    workspaces.value = workspaces.value.map((row) => row.name === name ? workspace : row);
  }, success);
}

function deploy() {
  if (selected.value && window.confirm(`Deploy ${selected.value.worker} to Cloudflare account ${selected.value.account_id}?`)) {
    void run("deploy");
  }
}

function generateKey() {
  key.value = Array.from(crypto.getRandomValues(new Uint8Array(32)), (byte) => byte.toString(16).padStart(2, "0")).join("");
  showKey.value = true;
}

function saveKey() {
  return run("save-key", { key: key.value });
}

onMounted(refresh);
</script>

<style scoped>
.social-connect, .social-panel, .social-key-form, .social-field {
  display: grid;
  gap: var(--usx-space-3, 0.75rem);
}
.social-connect { max-width: 54rem; }
.social-connect h2, .social-connect h3, .social-connect p { margin: 0; }
.social-panel {
  padding: var(--usx-space-4, 1rem);
  border: 1px solid var(--usx-color-border);
  border-radius: var(--usx-radius-md, 0.5rem);
}
.social-actions { display: flex; flex-wrap: wrap; gap: var(--usx-space-2, 0.5rem); }
.social-actions > :is(.social-picker, .usx-btn) {
  box-sizing: border-box;
  min-height: 2.75rem;
  max-width: 100%;
  margin: 0;
}
@media (max-width: 600px) {
  .social-actions {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .social-actions > :is(.social-picker, .usx-btn--primary) { grid-column: 1 / -1; }
}
@media (max-width: 480px) {
  .social-actions { grid-template-columns: minmax(0, 1fr); }
}
.social-field { gap: var(--usx-space-1, 0.25rem); }
.social-field :is(input, select) {
  min-width: 0;
  min-height: 2.25rem;
  color: var(--usx-color-text);
  background: var(--usx-color-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: var(--usx-radius-sm, 0.25rem);
  padding-inline: var(--usx-space-2, 0.5rem);
}
.social-picker { position: relative; min-width: 0; }
.social-picker select {
  appearance: none;
  width: 100%;
  min-height: 2.75rem;
  margin: 0;
  padding-inline-end: 2.25rem;
}
.social-picker select:focus {
  outline: none;
  box-shadow: none;
}
.social-picker select:focus-visible {
  outline: 2px solid var(--usx-color-primary);
  outline-offset: 2px;
}
.social-picker-chevron {
  position: absolute;
  inset-inline-end: 0.625rem;
  top: 50%;
  transform: translateY(-50%);
  pointer-events: none;
}
.social-details { display: grid; grid-template-columns: auto 1fr; gap: 0.25rem 1rem; margin: 0; }
.social-details dd { margin: 0; overflow-wrap: anywhere; }
.social-error { color: var(--usx-color-danger); }
</style>
