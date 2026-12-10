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
          <RouterLink class="usx-btn usx-btn--primary" to="/system?tab=social-connect#social-connection">
            <UIcon name="settings" /> Configure workspace
          </RouterLink>
        </div>
      </template>

      <template #step-1>
        <div v-if="setupKind === 'workspace'" class="social-setup__question">
          <h3>Give this workspace a content identity</h3>
          <p>The title, meta description, language, tags and CTA become default metadata for its JSON Feed and content engines.</p>
          <ul class="social-setup__checks" v-if="selected">
            <li><UIcon :name="selected.feed.title ? 'check_circle' : 'error_outline'" /> Feed title</li>
            <li><UIcon :name="selected.feed.description ? 'check_circle' : 'error_outline'" /> Meta description</li>
            <li><UIcon :name="selected.feed.tags.length ? 'check_circle' : 'info'" /> Default tags</li>
            <li><UIcon :name="selected.feed.cta.label || selected.feed.cta.url ? 'check_circle' : 'info'" /> Default call to action</li>
          </ul>
          <RouterLink class="usx-btn usx-btn--primary" to="/system?tab=social-connect#publication-feed">
            <UIcon name="edit_note" /> Set publication defaults
          </RouterLink>
        </div>
        <div v-else class="social-setup__question">
          <h3>Connect the Cloudflare media sources</h3>
          <p>The CogSend API key is used only by the local uCore backend. The vault path points to your visible user documents.</p>
          <ul class="social-setup__checks" v-if="selected">
            <li><UIcon :name="selected.has_api_key ? 'check_circle' : 'error_outline'" /> CogSend personal API key</li>
            <li><UIcon :name="selected.vault ? 'check_circle' : 'error_outline'" /> Social vault path</li>
            <li><UIcon :name="selected.url ? 'check_circle' : 'error_outline'" /> CogSend workspace URL</li>
          </ul>
          <RouterLink class="usx-btn usx-btn--primary" to="/system?tab=social-connect#social-local">
            <UIcon name="key" /> Connect media sources
          </RouterLink>
        </div>
      </template>

      <template #step-2>
        <div v-if="setupKind === 'workspace'" class="social-setup__question">
          <h3>Connect CogSend and the local vault</h3>
          <p>Secrets remain in uCore's encrypted store. Complete these before deploying or opening the workspace.</p>
          <ul class="social-setup__checks" v-if="selected">
            <li><UIcon :name="selected.has_key ? 'check_circle' : 'error_outline'" /> Workspace encryption key</li>
            <li><UIcon :name="selected.url ? 'check_circle' : 'error_outline'" /> Cloudflare workspace URL</li>
            <li><UIcon :name="selected.profile ? 'check_circle' : 'info'" /> Wrangler profile</li>
          </ul>
          <RouterLink class="usx-btn usx-btn--primary" to="/system?tab=social-connect#social-connection">
            <UIcon name="cloud" /> Complete workspace connection
          </RouterLink>
        </div>
        <div v-else class="social-setup__question">
          <h3>Index local media, then sync to R2</h3>
          <ol class="social-setup__restart">
            <li>Add reusable originals to the vault <code>library/</code> folder.</li>
            <li>Place current post attachments in <code>staging/</code>.</li>
            <li>Open the Social Dashboard and run <strong>Sync local to R2</strong>.</li>
            <li>Keep the generated Markdown and JSON indexes; media binaries stay ignored.</li>
          </ol>
          <RouterLink class="usx-btn usx-btn--primary" to="/?tab=social">
            <UIcon name="perm_media" /> Open media library
          </RouterLink>
        </div>
      </template>

      <template #step-3>
        <div v-if="setupKind === 'workspace'" class="social-setup__question">
          <h3>Restart uCore and verify the pages</h3>
          <ol class="social-setup__restart">
            <li>Quit and reopen the uCore app, or restart its local launch service.</li>
            <li>Open the Social Dashboard and confirm the selected workspace appears.</li>
            <li>Check the Cloudflare media library and create one draft feed item.</li>
            <li>Return here if a requirement still shows as incomplete.</li>
          </ol>
          <div class="social-setup__actions">
            <button class="usx-btn" type="button" @click="refresh"><UIcon name="refresh" /> Re-check setup</button>
            <RouterLink class="usx-btn usx-btn--primary" to="/?tab=social">Open Social Dashboard</RouterLink>
          </div>
        </div>
        <div v-else class="social-setup__question">
          <h3>Verify Card and List views</h3>
          <ol class="social-setup__restart">
            <li>Confirm CogSend/R2 media and local vault media appear together.</li>
            <li>Switch between Card and List views.</li>
            <li>Open a publication feed item and attach indexed media.</li>
            <li>Run the sync command again; unchanged SHA-256 records should be skipped.</li>
          </ol>
          <div class="social-setup__actions">
            <button class="usx-btn" type="button" @click="refresh"><UIcon name="refresh" /> Re-check setup</button>
            <RouterLink class="usx-btn usx-btn--primary" to="/?tab=social">Open Social Dashboard</RouterLink>
          </div>
        </div>
      </template>

      <template #footer-center>
        <span>{{ remaining }} required setup {{ remaining === 1 ? "step" : "steps" }} remaining</span>
      </template>
    </StoryWizard>
  </main>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { listSocialWorkspaces, type SocialWorkspace } from "../../api/social";
import StoryWizard from "../../skills/organisms/StoryWizard.vue";
import UIcon from "../../skills/atoms/UIcon.vue";

const route = useRoute();
const router = useRouter();
const step = ref(0);
const workspaces = ref<SocialWorkspace[]>([]);
const selectedName = ref(String(route.query.workspace || localStorage.getItem("ucore.socials.selected-workspace") || ""));
const setupKind = computed(() => String(route.query.story || "workspace") === "media" ? "media" : "workspace");
const selected = computed(() => workspaces.value.find((workspace) => workspace.name === selectedName.value));
const loading = ref(true);
const error = ref("");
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
const remaining = computed(() => selected.value ? (setupKind.value === "media" ? [
  selected.value.has_api_key,
  selected.value.vault,
  selected.value.url,
] : [
  selected.value.url,
  selected.value.feed.title,
  selected.value.feed.description,
  selected.value.has_key,
]).filter((value) => !value).length : setupKind.value === "media" ? 3 : 4);

watch(selectedName, (value) => {
  localStorage.setItem("ucore.socials.selected-workspace", value);
});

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

function finish() {
  void router.push("/?tab=social");
}

onMounted(refresh);
</script>

<style scoped>
.social-setup { min-height: 100dvh; display: grid; grid-template-rows: auto auto 1fr; color: var(--usx-color-on-surface); background: var(--usx-color-background); }
.social-setup__top { display: flex; align-items: center; justify-content: space-between; gap: 1rem; padding: 0.75rem 1.25rem; }
.social-setup__error, .social-setup__loading { margin: 1rem; }
.social-setup__error { color: var(--usx-color-danger); }
.social-setup :deep(.story-wizard) { width: min(100%, 60rem); min-height: 0; margin: auto; }
.social-setup__question { display: grid; justify-items: start; gap: 1rem; max-width: 46rem; margin: auto; }
.social-setup__question h3, .social-setup__question p { margin: 0; }
.social-setup__question label { display: grid; gap: 0.35rem; min-width: min(22rem, 100%); }
.social-setup__question select {
  min-height: 2.5rem; padding: 0.5rem 0.75rem; color: var(--usx-color-on-surface);
  background: var(--usx-color-surface); border: 1px solid var(--usx-color-border); border-radius: var(--usx-radius-sm);
}
.social-setup__facts { display: grid; grid-template-columns: auto 1fr; gap: 0.5rem 1rem; width: 100%; margin: 0; }
.social-setup__facts dd { margin: 0; overflow-wrap: anywhere; }
.social-setup__checks { display: grid; gap: 0.65rem; padding: 0; margin: 0; list-style: none; }
.social-setup__checks li { display: flex; align-items: center; gap: 0.5rem; }
.social-setup__restart { display: grid; gap: 0.75rem; margin: 0; padding-inline-start: 1.5rem; }
.social-setup__actions { display: flex; gap: 0.5rem; flex-wrap: wrap; }
</style>
