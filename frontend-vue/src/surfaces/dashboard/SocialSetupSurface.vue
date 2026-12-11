<template>
  <main class="social-setup" aria-label="uSocial Setup Story">
    <header class="social-setup__top">
      <RouterLink class="usx-btn" to="/?tab=social"><UIcon name="close" /> Leave setup</RouterLink>
      <span>{{ selected?.name || "Choose a workspace" }}</span>
    </header>

    <p v-if="error" class="social-setup__error" role="alert">{{ error }}</p>
    <p v-else-if="loading" class="social-setup__loading" role="status">Checking uSocial setup…</p>
    <StoryWizard
      v-else
      v-model="step"
      :steps="steps"
      :allow-jump="true"
      :next-disabled="!canContinue"
      finish-label="Open Social"
      @finish="finish"
    >
      <template #step-0>
        <div class="social-setup__question">
          <h3>Choose the publishing workspace</h3>
          <label>
            Workspace
            <select v-model="selectedName">
              <option v-for="workspace in workspaces" :key="workspace.name" :value="workspace.name">
                {{ workspace.name }}
              </option>
            </select>
          </label>
          <dl class="social-setup__facts" v-if="selected">
            <dt>Cloudflare Worker</dt><dd>{{ selected.worker }}</dd>
            <dt>Account</dt><dd>{{ selected.account_id }}</dd>
            <dt>Workspace URL</dt><dd>{{ selected.url || "Still required" }}</dd>
          </dl>
          <p v-if="!workspaces.length">No workspaces yet. Create one in System → uSocial first.</p>
        </div>
      </template>

      <template #step-1>
        <div v-if="setupKind === 'workspace'" class="social-setup__question">
          <h3>Give this workspace a content identity</h3>
          <p>These defaults become the JSON Feed metadata for CogSend, uHome and content engines.</p>
          <form class="social-setup__form" @submit.prevent="saveFeed">
            <label>Feed title<input v-model.trim="form.feedTitle" maxlength="120" required :disabled="busy" /></label>
            <label>Meta description<textarea v-model.trim="form.feedDescription" maxlength="500" rows="3" :disabled="busy" /></label>
            <div class="social-setup__row">
              <label>Language<input v-model.trim="form.feedLanguage" maxlength="16" :disabled="busy" /></label>
              <label>Default tags<input v-model.trim="form.feedTags" placeholder="theatre, culture" :disabled="busy" /></label>
            </div>
            <div class="social-setup__row">
              <label>Default CTA<input v-model.trim="form.ctaLabel" maxlength="80" placeholder="Book tickets" :disabled="busy" /></label>
              <label>Default CTA URL<input v-model.trim="form.ctaUrl" type="url" placeholder="https://" :disabled="busy" /></label>
            </div>
            <button class="usx-btn usx-btn--primary" :disabled="busy"><UIcon name="save" /> Save feed defaults</button>
          </form>
          <ul class="social-setup__checks" v-if="readiness">
            <li><UIcon :name="readiness.feedTitle ? 'check_circle' : 'error_outline'" /> Feed title</li>
            <li><UIcon :name="readiness.feedDescription ? 'check_circle' : 'error_outline'" /> Meta description</li>
          </ul>
        </div>
        <div v-else class="social-setup__question">
          <h3>Connect the Cloudflare media sources</h3>
          <p>The CogSend API key is used only by the local uCore backend. The vault path points to your visible user documents.</p>
          <form class="social-setup__form" @submit.prevent="saveMediaConnection">
            <label>
              CogSend personal API key
              <input v-model.trim="form.apiKey" type="password" autocomplete="off"
                placeholder="Paste a read-capable CogSend API key" :disabled="busy" />
              <small v-if="selected?.has_api_key">A key is already stored. Saving here replaces it.</small>
            </label>
            <label>
              Workspace vault
              <input v-model.trim="form.vaultPath" required :disabled="busy" />
              <small>Choose a path beneath your Vault or Shared documents.</small>
            </label>
            <button class="usx-btn usx-btn--primary" :disabled="busy"><UIcon name="save" /> Save media connection</button>
          </form>
          <ul class="social-setup__checks" v-if="readiness">
            <li><UIcon :name="readiness.apiKey ? 'check_circle' : 'error_outline'" /> CogSend personal API key</li>
            <li><UIcon :name="readiness.vault ? 'check_circle' : 'error_outline'" /> Social vault path</li>
            <li><UIcon :name="readiness.url ? 'check_circle' : 'error_outline'" /> CogSend workspace URL</li>
          </ul>
        </div>
      </template>

      <template #step-2>
        <div v-if="setupKind === 'workspace'" class="social-setup__question">
          <h3>Connect Cloudflare and save the workspace secret</h3>
          <p>Secrets stay in uCore's encrypted store. The encryption key is required to claim a new CogSend instance.</p>
          <form class="social-setup__form" @submit.prevent="saveConnection">
            <label>Workspace URL<input v-model.trim="form.url" type="url" placeholder="https://usocial.example.workers.dev" :disabled="busy" /></label>
            <label>Wrangler profile (optional)<input v-model.trim="form.profile" maxlength="64" :disabled="busy" /></label>
            <button class="usx-btn usx-btn--primary" :disabled="busy"><UIcon name="save" /> Save connection</button>
          </form>
          <form v-if="selected && !selected.has_key" class="social-setup__form" @submit.prevent="saveEncryptionKey">
            <label>
              Encryption key (64 hex characters)
              <input v-model.trim="form.encryptionKey" :type="form.showKey ? 'text' : 'password'"
                pattern="[0-9a-fA-F]{64}" maxlength="64" required :disabled="busy" />
            </label>
            <div class="social-setup__actions">
              <button class="usx-btn" type="button" :disabled="busy" @click="generateKey"><UIcon name="key" /> Generate key</button>
              <button class="usx-btn" type="button" :disabled="busy || !form.encryptionKey" @click="form.showKey = !form.showKey">
                <UIcon :name="form.showKey ? 'visibility_off' : 'visibility'" /> {{ form.showKey ? "Hide" : "Show" }}
              </button>
              <button class="usx-btn usx-btn--primary" :disabled="busy || !form.encryptionKey"><UIcon name="save" /> Save key</button>
            </div>
          </form>
          <ul class="social-setup__checks" v-if="readiness">
            <li><UIcon :name="readiness.encryptionKey ? 'check_circle' : 'error_outline'" /> Workspace encryption key</li>
            <li><UIcon :name="readiness.url ? 'check_circle' : 'error_outline'" /> Cloudflare workspace URL</li>
          </ul>
        </div>
        <div v-else class="social-setup__question">
          <h3>Index local media, then sync to R2</h3>
          <ol class="social-setup__restart">
            <li>Add reusable originals to the vault <code>library/</code> folder.</li>
            <li>Place current post attachments in <code>staging/</code>.</li>
            <li>Run the sync below — only unsynced SHA-256 records upload.</li>
            <li>Keep the generated Markdown and JSON indexes; media binaries stay ignored.</li>
          </ol>
          <div class="social-setup__actions">
            <button class="usx-btn usx-btn--primary" type="button" :disabled="busy || !selected" @click="syncMedia">
              <UIcon name="cloud_upload" /> Sync local media to R2
            </button>
            <RouterLink class="usx-btn" to="/?tab=social"><UIcon name="perm_media" /> Open media library</RouterLink>
          </div>
        </div>
      </template>

      <template #step-3>
        <div class="social-setup__question">
          <h3>{{ setupKind === "media" ? "Verify the media library" : "Restart uCore and verify" }}</h3>
          <ol v-if="setupKind === 'workspace'" class="social-setup__restart">
            <li>Quit and reopen the uCore app, or restart its local launch service.</li>
            <li>Open the Social Dashboard and confirm the selected workspace appears.</li>
            <li>Check the Cloudflare media library and create one draft feed item.</li>
            <li>Return here if a requirement still shows as incomplete.</li>
          </ol>
          <ol v-else class="social-setup__restart">
            <li>Confirm CogSend/R2 media and local vault media appear together.</li>
            <li>Switch between Card and List views.</li>
            <li>Open a publication feed item and attach indexed media.</li>
            <li>Run the sync again; unchanged SHA-256 records should be skipped.</li>
          </ol>
          <div class="social-setup__actions">
            <button class="usx-btn" type="button" @click="refresh"><UIcon name="refresh" /> Re-check setup</button>
            <RouterLink class="usx-btn usx-btn--primary" to="/?tab=social">Open Social Dashboard</RouterLink>
          </div>
        </div>
      </template>

      <template #footer-center>
        <div class="social-setup__footer-actions">
          <button v-if="step === 0" class="usx-btn"
            type="button" :disabled="busy" @click="refresh">
            <UIcon name="refresh" /> Refresh workspaces
          </button>
          <button v-else-if="step === 1 && setupKind === 'workspace'" class="usx-btn usx-btn--primary"
            type="button" :disabled="busy" @click="saveFeed">
            <UIcon name="save" /> Save feed defaults
          </button>
          <button v-else-if="step === 1" class="usx-btn usx-btn--primary"
            type="button" :disabled="busy" @click="saveMediaConnection">
            <UIcon name="save" /> Save media connection
          </button>
          <button v-else-if="step === 2 && setupKind === 'workspace'" class="usx-btn usx-btn--primary"
            type="button" :disabled="busy" @click="saveConnection">
            <UIcon name="save" /> Save connection
          </button>
          <button v-else-if="step === 2" class="usx-btn usx-btn--primary"
            type="button" :disabled="busy || !selected" @click="syncMedia">
            <UIcon name="cloud_upload" /> Sync media to R2
          </button>
          <button v-else-if="step === 3" class="usx-btn"
            type="button" :disabled="busy" @click="refresh">
            <UIcon name="refresh" /> Re-check setup
          </button>
          <span v-if="readiness?.complete">Setup complete for {{ selected?.name }}</span>
          <span v-else>{{ remaining }} required setup {{ remaining === 1 ? "step" : "steps" }} remaining</span>
        </div>
      </template>
    </StoryWizard>
  </main>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  listSocialWorkspaces,
  socialAction,
  socialReadiness,
  type SocialSetupKind,
  type SocialWorkspace,
} from "../../api/social";
import StoryWizard from "../../skills/organisms/StoryWizard.vue";
import UIcon from "../../skills/atoms/UIcon.vue";

const route = useRoute();
const router = useRouter();
const step = ref(0);
const workspaces = ref<SocialWorkspace[]>([]);
const selectedName = ref(String(route.query.workspace || localStorage.getItem("ucore.socials.selected-workspace") || ""));
const setupKind = computed<SocialSetupKind>(() => String(route.query.story || "workspace") === "media" ? "media" : "workspace");
const selected = computed(() => workspaces.value.find((workspace) => workspace.name === selectedName.value));
const readiness = computed(() => selected.value ? socialReadiness(selected.value, setupKind.value) : null);
const remaining = computed(() => readiness.value?.remaining ?? 0);
const loading = ref(true);
const busy = ref(false);
const error = ref("");
const form = reactive({
  feedTitle: "",
  feedDescription: "",
  feedLanguage: "en",
  feedTags: "",
  ctaLabel: "",
  ctaUrl: "",
  url: "",
  profile: "",
  encryptionKey: "",
  showKey: false,
  apiKey: "",
  vaultPath: "",
});
const steps = computed(() => setupKind.value === "media" ? [
  { title: "Choose the media workspace", subtitle: "Use the same identity as the selected CogSend instance." },
  { title: "Connect CogSend and the vault", subtitle: "Read Cloudflare media while keeping local documents visible." },
  { title: "Index and sync media", subtitle: "Hash local payloads and upload only unsynced objects." },
  { title: "Verify the media library", subtitle: "Confirm Card and List views show both sources." },
] : [
  { title: "Choose the workspace", subtitle: "Start with one publishing identity and Cloudflare target." },
  { title: "Describe the publication feed", subtitle: "Make every post useful to people and content engines." },
  { title: "Connect Cloudflare credentials", subtitle: "Save the secrets required to operate this workspace." },
  { title: "Restart and verify", subtitle: "Load the committed backend and frontend together." },
]);
const canContinue = computed(() => {
  if (!selected.value) return false;
  if (step.value === 0) return true;
  if (step.value === 1) return setupKind.value === "media"
    ? readiness.value?.apiKey === true
    : Boolean(readiness.value?.feedTitle && readiness.value?.feedDescription);
  if (step.value === 2) return setupKind.value === "media"
    ? true
    : Boolean(readiness.value?.encryptionKey && readiness.value?.url);
  return true;
});

watch(selectedName, (value) => {
  localStorage.setItem("ucore.socials.selected-workspace", value);
});

watch(selected, (workspace) => {
  if (!workspace) return;
  form.feedTitle = workspace.feed.title;
  form.feedDescription = workspace.feed.description;
  form.feedLanguage = workspace.feed.language;
  form.feedTags = workspace.feed.tags.join(", ");
  form.ctaLabel = workspace.feed.cta.label;
  form.ctaUrl = workspace.feed.cta.url;
  form.url = workspace.url;
  form.profile = workspace.profile;
  form.vaultPath = workspace.vault;
  form.apiKey = "";
  form.encryptionKey = "";
  form.showKey = false;
}, { immediate: true });

async function refresh() {
  loading.value = true;
  error.value = "";
  try {
    workspaces.value = await listSocialWorkspaces();
    if (!selected.value) selectedName.value = workspaces.value[0]?.name || "";
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : "uSocial setup is unavailable.";
  } finally {
    loading.value = false;
  }
}

async function run(action: string, body: Record<string, unknown>) {
  if (!selected.value || busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    const updated = await socialAction<SocialWorkspace>(selected.value.name, action, body);
    workspaces.value = workspaces.value.map((row) => row.name === updated.name ? updated : row);
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : "Setup could not be saved.";
  } finally {
    busy.value = false;
  }
}

function saveFeed() {
  return run("feed-settings", {
    feed: {
      title: form.feedTitle,
      description: form.feedDescription,
      language: form.feedLanguage,
      tags: form.feedTags.split(",").map((tag) => tag.trim()).filter(Boolean),
      cta: { label: form.ctaLabel, url: form.ctaUrl },
    },
  });
}

function saveConnection() {
  return run("settings", { url: form.url, profile: form.profile });
}

function saveEncryptionKey() {
  return run("save-key", { key: form.encryptionKey }).then(() => {
    form.encryptionKey = "";
    form.showKey = false;
  });
}

function saveMediaConnection() {
  const name = selected.value?.name;
  if (!name) return;
  return (async () => {
    if (form.apiKey) await run("save-api-key", { api_key: form.apiKey });
    form.apiKey = "";
    await run("vault-settings", { vault: form.vaultPath });
  })();
}

function syncMedia() {
  return run("sync", {});
}

function generateKey() {
  form.encryptionKey = Array.from(crypto.getRandomValues(new Uint8Array(32)), (byte) =>
    byte.toString(16).padStart(2, "0")).join("");
  form.showKey = true;
}

function finish() {
  void router.push("/?tab=social");
}

onMounted(refresh);
</script>

<style scoped>
.social-setup { height: 100dvh; display: grid; grid-template-rows: auto 1fr; color: var(--usx-color-on-surface); background: var(--usx-color-background); }
.social-setup__top { display: flex; align-items: center; justify-content: space-between; gap: 1rem; padding: 0.75rem 1.25rem; }
.social-setup__error, .social-setup__loading { margin: 1rem; }
.social-setup__error { color: var(--usx-color-danger); }
.social-setup :deep(.story-wizard) { width: min(100%, 60rem); height: 100%; min-height: 0; margin: auto; }
/* One item per screen: the stage takes the remaining height and the slide
   scrolls only when its content overflows. The slide must be in normal flow
   (not absolute) so the stage sizes to it instead of collapsing. */
.social-setup :deep(.story-wizard__stage) { flex: 1 1 0; min-height: 0; overflow-y: auto; }
.social-setup :deep(.story-wizard__slide) { position: relative; inset: auto; padding: var(--usx-spacing-md); }
.social-setup__question { display: grid; justify-items: start; gap: 1rem; max-width: 46rem; margin: auto; }
.social-setup__question h3, .social-setup__question p { margin: 0; }
.social-setup__question label { display: grid; gap: 0.35rem; min-width: min(22rem, 100%); }
.social-setup__question :is(input, select, textarea) {
  box-sizing: border-box; min-width: 0; min-height: 2.5rem; padding: 0.5rem 0.75rem;
  color: var(--usx-color-on-surface); background: var(--usx-color-surface);
  border: 1px solid var(--usx-color-border); border-radius: var(--usx-radius-sm);
}
.social-setup__question textarea { resize: vertical; }
.social-setup__form { display: grid; gap: 0.75rem; width: 100%; }
.social-setup__row { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0.75rem; }
.social-setup__facts { display: grid; grid-template-columns: auto 1fr; gap: 0.5rem 1rem; width: 100%; margin: 0; }
.social-setup__facts dd { margin: 0; overflow-wrap: anywhere; }
.social-setup__checks { display: grid; gap: 0.65rem; padding: 0; margin: 0; list-style: none; }
.social-setup__checks li { display: flex; align-items: center; gap: 0.5rem; }
.social-setup__restart { display: grid; gap: 0.75rem; margin: 0; padding-inline-start: 1.5rem; }
.social-setup__actions { display: flex; gap: 0.5rem; flex-wrap: wrap; }
.social-setup__footer-actions { display: flex; align-items: center; gap: 0.75rem; flex-wrap: wrap; justify-content: center; }
@media (max-width: 640px) {
  .social-setup__row { grid-template-columns: 1fr; }
  .social-setup__top { padding: 0.5rem 0.75rem; }
  .social-setup :deep(.story-wizard__header) { padding: var(--usx-spacing-md) var(--usx-spacing-md) var(--usx-spacing-sm); }
  .social-setup :deep(.story-wizard__title) { font-size: var(--usx-font-size-lg); }
  .social-setup :deep(.story-wizard__subtitle) { font-size: var(--usx-font-size-xs); }
  .social-setup :deep(.story-wizard__dots) { padding: var(--usx-spacing-xs) var(--usx-spacing-md); }
  .social-setup :deep(.story-wizard__slide) { padding: var(--usx-spacing-sm); }
  .social-setup :deep(.story-wizard__nav) { padding: var(--usx-spacing-sm); gap: var(--usx-spacing-sm); }
  .social-setup :deep(.story-wizard__nav-btn) { padding: var(--usx-spacing-xs) var(--usx-spacing-md); font-size: var(--usx-font-size-xs); }
  .social-setup :deep(.story-wizard__nav-center) { font-size: var(--usx-font-size-xs); text-align: center; }
  .social-setup__question { gap: 0.75rem; }
  .social-setup__question label { min-width: 0; width: 100%; }
  .social-setup__question :is(input, select, textarea) { min-height: 2.25rem; font-size: var(--usx-font-size-sm); }
  .social-setup__facts { grid-template-columns: 1fr; gap: 0.25rem; }
}
</style>
