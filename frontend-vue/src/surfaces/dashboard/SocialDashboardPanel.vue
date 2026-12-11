<template>
  <section class="social-dashboard" aria-labelledby="social-dashboard-title">
    <header class="social-dashboard__header">
      <div>
        <h1 id="social-dashboard-title">Social</h1>
        <p>Publish from one workspace, with media and content-engine metadata kept together.</p>
      </div>
      <RouterLink class="usx-btn" to="/system?tab=social-connect">
        <UIcon name="settings" aria-hidden="true" /> Workspace settings
      </RouterLink>
    </header>

    <aside v-if="selected && setupRemaining" class="social-dashboard__setup-story" aria-label="uSocial setup">
      <div><strong>uSocial Setup Story</strong><span>{{ setupRemaining }} required {{ setupRemaining === 1 ? "step" : "steps" }} remaining for {{ selected.name }}.</span></div>
      <RouterLink class="usx-btn usx-btn--primary"
        :to="`/social/setup?story=${selected.has_api_key ? 'workspace' : 'media'}&workspace=${encodeURIComponent(selected.name)}`">
        <UIcon name="auto_stories" /> Continue setup
      </RouterLink>
    </aside>

    <div class="social-dashboard__toolbar">
      <label class="social-dashboard__workspace">
        <span>Workspace</span>
        <select v-model="selectedName" :disabled="busy || loading">
          <option v-for="workspace in workspaces" :key="workspace.name" :value="workspace.name">
            {{ workspace.name }}
          </option>
        </select>
      </label>
      <a v-if="selected?.url" class="usx-btn usx-btn--primary" :href="selected.url"
        target="_blank" rel="noopener noreferrer">
        <UIcon name="open_in_new" aria-hidden="true" /> Open uSocial
      </a>
      <button class="usx-btn" type="button" :disabled="busy || loading" @click="refresh">
        <UIcon name="refresh" aria-hidden="true" /> Refresh
      </button>
      <a v-if="selected" class="usx-btn" :href="`${apiBase}${selected.feed_url}`" download>
        <UIcon name="rss_feed" aria-hidden="true" /> JSON Feed
      </a>
    </div>

    <p v-if="loading" class="social-dashboard__notice" role="status">Loading workspace…</p>
    <p v-if="error" class="social-dashboard__error" role="alert">{{ error }}</p>
    <p v-if="notice" class="social-dashboard__notice" role="status">{{ notice }}</p>
    <p v-if="warning" class="social-dashboard__warning" role="status">{{ warning }}</p>

    <section v-if="selected" class="social-dashboard__summary" aria-label="Workspace summary">
      <div><strong>{{ feedSettings?.title }}</strong><span>{{ feedSettings?.description || "Add a feed description in Workspace settings." }}</span></div>
      <div><strong>{{ media.length }}</strong><span>media items</span></div>
      <div><strong>{{ feedItems.length }}</strong><span>feed items</span></div>
      <div><strong>{{ unsyncedLocalCount }}</strong><span>local files to sync</span></div>
    </section>

    <div v-if="selected" class="social-dashboard__section-tabs" role="tablist" aria-label="Social content">
      <button class="usx-btn" :class="{ 'social-dashboard__section-tab--active': section === 'media' }"
        type="button" role="tab" :aria-selected="section === 'media'" @click="section = 'media'">
        <UIcon name="perm_media" /> Media library
      </button>
      <button class="usx-btn" :class="{ 'social-dashboard__section-tab--active': section === 'feed' }"
        type="button" role="tab" :aria-selected="section === 'feed'" @click="section = 'feed'">
        <UIcon name="rss_feed" /> Publication feed
      </button>
    </div>

    <template v-if="section === 'media' && selected">
      <div class="social-dashboard__section-head">
        <div>
          <h2>Media library</h2>
          <p>CogSend/R2 assets and the selected workspace vault index.</p>
        </div>
        <div class="social-dashboard__actions">
          <button class="usx-btn usx-btn--primary" type="button"
            :disabled="busy || !unsyncedLocalCount" @click="syncMedia">
            <UIcon name="cloud_upload" /> Sync local to R2
          </button>
          <div class="social-dashboard__view-toggle" aria-label="Media layout">
            <button class="usx-btn" :class="{ 'is-active': view === 'card' }" type="button"
              aria-label="Card view" title="Card view" @click="view = 'card'">
              <UIcon name="grid_view" />
            </button>
            <button class="usx-btn" :class="{ 'is-active': view === 'list' }" type="button"
              aria-label="List view" title="List view" @click="view = 'list'">
              <UIcon name="view_list" />
            </button>
          </div>
        </div>
      </div>

      <div class="social-dashboard__media" :class="`social-dashboard__media--${view}`">
        <article v-for="item in media" :key="`${item.source}-${item.id}`" class="social-dashboard__media-item">
          <div class="social-dashboard__preview">
            <img v-if="item.preview_url && item.mime.startsWith('image/')"
              :src="`${apiBase}${item.preview_url}`" :alt="item.alt_text || item.title" loading="lazy" />
            <UIcon v-else :name="mediaIcon(item.mime)" aria-hidden="true" />
          </div>
          <div class="social-dashboard__media-copy">
            <strong>{{ item.title }}</strong>
            <span>{{ item.mime }} · {{ formatBytes(item.size) }}</span>
            <span>{{ item.source === "cogsend" ? "Cloudflare / CogSend" : `${item.area}: ${item.path}` }}</span>
          </div>
          <span class="social-dashboard__badge" :class="{ 'social-dashboard__badge--local': !item.synced }">
            {{ item.synced ? "Synced" : "Local" }}
          </span>
        </article>
        <p v-if="!media.length" class="social-dashboard__empty">No media has been indexed for this workspace.</p>
      </div>
    </template>

    <template v-else-if="selected">
      <div class="social-dashboard__section-head">
        <div>
          <h2>Publication feed</h2>
          <p>Titles, descriptions, tags, calls to action and source media for social and content engines.</p>
        </div>
        <button class="usx-btn usx-btn--primary" type="button" @click="showComposer = !showComposer">
          <UIcon :name="showComposer ? 'close' : 'add'" /> {{ showComposer ? "Close" : "New feed item" }}
        </button>
      </div>

      <form v-if="showComposer" class="social-dashboard__composer" @submit.prevent="createFeedItem">
        <label>Title<input v-model.trim="draft.title" maxlength="160" required :disabled="busy" /></label>
        <label>Meta description<textarea v-model.trim="draft.metaDescription" maxlength="500" rows="3" /></label>
        <label>Post / content body<textarea v-model.trim="draft.body" rows="6" required /></label>
        <label>Tags<input v-model.trim="draft.tags" placeholder="theatre, opening-night" /></label>
        <div class="social-dashboard__composer-row">
          <label>CTA label<input v-model.trim="draft.ctaLabel" maxlength="80" placeholder="Book tickets" /></label>
          <label>CTA URL<input v-model.trim="draft.ctaUrl" type="url" placeholder="https://" /></label>
          <label>Status<select v-model="draft.status">
            <option value="draft">Draft</option><option value="ready">Ready</option>
            <option value="scheduled">Scheduled</option><option value="published">Published</option>
          </select></label>
        </div>
        <div class="social-dashboard__actions">
          <button class="usx-btn usx-btn--primary" :disabled="busy"><UIcon name="save" /> Save feed item</button>
        </div>
        <fieldset class="social-dashboard__media-picks">
          <legend>Media references</legend>
          <label v-for="item in media" :key="`${item.source}-${item.id}`">
            <input v-model="draft.media" type="checkbox"
              :value="item.r2_key || item.storage_key || item.path" />
            <span>{{ item.title }}</span>
            <small>{{ item.source === "cogsend" ? "CogSend" : item.area }}</small>
          </label>
        </fieldset>
      </form>

      <div class="social-dashboard__feed-list">
        <article v-for="item in feedItems" :key="item.id" class="social-dashboard__feed-item">
          <div class="social-dashboard__feed-copy">
            <span class="social-dashboard__eyebrow">{{ item.status }}</span>
            <h3>{{ item.title }}</h3>
            <p>{{ item.meta_description || item.body }}</p>
            <div class="social-dashboard__tags">
              <span v-for="tag in item.tags" :key="tag">#{{ tag }}</span>
            </div>
            <a v-if="item.cta.url" class="usx-btn" :href="item.cta.url" target="_blank" rel="noopener noreferrer">
              {{ item.cta.label || "Open call to action" }} <UIcon name="arrow_forward" />
            </a>
            <form class="social-dashboard__schedule" @submit.prevent="scheduleItem(item)">
              <label>Schedule for<input v-model="scheduleRunAt[item.id]" type="datetime-local" required /></label>
              <fieldset class="social-dashboard__accounts">
                <legend>Accounts</legend>
                <label v-for="account in connections" :key="account.id">
                  <input v-model="scheduleAccounts[item.id]" type="checkbox" :value="account.id" />
                  <span>{{ account.handle || account.id }}</span>
                  <small>{{ account.platform }}</small>
                </label>
                <p v-if="!connections.length">Save a CogSend API key to list accounts.</p>
              </fieldset>
              <button class="usx-btn usx-btn--primary" type="submit" :disabled="busy">
                <UIcon name="schedule" /> Schedule via CogSend
              </button>
            </form>
          </div>
          <code>{{ item.id }}</code>
        </article>
        <p v-if="!feedItems.length" class="social-dashboard__empty">No feed records yet. Add the first item above.</p>
      </div>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { UCORE_BASE } from "../../api/base";
import {
  getSocialConnections,
  getSocialFeed,
  getSocialMedia,
  listSocialWorkspaces,
  queueCogsendSchedule,
  socialAction,
  type SocialConnection,
  type SocialFeedItem,
  type SocialFeedSettings,
  type SocialMediaItem,
  type SocialWorkspace,
} from "../../api/social";
import UIcon from "../../skills/atoms/UIcon.vue";

const apiBase = UCORE_BASE;
const selectionKey = "ucore.socials.selected-workspace";
const workspaces = ref<SocialWorkspace[]>([]);
const selectedName = ref(localStorage.getItem(selectionKey) || "");
const selected = computed(() => workspaces.value.find((item) => item.name === selectedName.value));
const media = ref<SocialMediaItem[]>([]);
const feedItems = ref<SocialFeedItem[]>([]);
const feedSettings = ref<SocialFeedSettings | null>(null);
const warning = ref("");
const error = ref("");
const notice = ref("");
const loading = ref(false);
const busy = ref(false);
const section = ref<"media" | "feed">("media");
const view = ref<"card" | "list">("card");
const showComposer = ref(false);
const draft = reactive({
  title: "",
  metaDescription: "",
  body: "",
  tags: "",
  ctaLabel: "",
  ctaUrl: "",
  status: "draft" as SocialFeedItem["status"],
  media: [] as string[],
});
const connections = ref<SocialConnection[]>([]);
const scheduleRunAt = reactive<Record<string, string>>({});
const scheduleAccounts = reactive<Record<string, string[]>>({});
const unsyncedLocalCount = computed(() => media.value.filter((item) => item.source === "local" && !item.synced).length);
const setupRemaining = computed(() => selected.value ? [
  selected.value.url,
  selected.value.feed.description,
  selected.value.has_key,
  selected.value.has_api_key,
  selected.value.vault,
].filter((value) => !value).length : 0);

watch(selectedName, async (name) => {
  localStorage.setItem(selectionKey, name);
  if (name) await refreshContent();
});

async function refresh() {
  loading.value = true;
  error.value = "";
  try {
    workspaces.value = await listSocialWorkspaces();
    if (!selected.value) selectedName.value = workspaces.value[0]?.name || "";
    if (selected.value) await refreshContent();
  } catch (failure) {
    error.value = message(failure);
  } finally {
    loading.value = false;
  }
}

async function refreshContent() {
  const name = selectedName.value;
  if (!name) return;
  loading.value = true;
  try {
    const [mediaReport, feedReport, accountList] = await Promise.all([
      getSocialMedia(name),
      getSocialFeed(name),
      getSocialConnections(name).catch(() => [] as SocialConnection[]),
    ]);
    if (name !== selectedName.value) return;
    media.value = mediaReport.items;
    warning.value = mediaReport.warning;
    feedItems.value = feedReport.items;
    feedSettings.value = feedReport.feed;
    connections.value = accountList;
  } catch (failure) {
    error.value = message(failure);
  } finally {
    if (name === selectedName.value) loading.value = false;
  }
}

async function syncMedia() {
  if (!selected.value || busy.value) return;
  busy.value = true;
  notice.value = "Syncing local media to Cloudflare R2…";
  error.value = "";
  try {
    await socialAction(selected.value.name, "sync");
    await refreshContent();
    notice.value = "Local media synced and indexed.";
  } catch (failure) {
    notice.value = "";
    error.value = message(failure);
  } finally {
    busy.value = false;
  }
}

async function createFeedItem() {
  if (!selected.value || busy.value) return;
  busy.value = true;
  error.value = "";
  notice.value = "Saving feed item…";
  try {
    await socialAction(selected.value.name, "feed-item", {
      title: draft.title,
      meta_description: draft.metaDescription,
      body: draft.body,
      tags: draft.tags.split(",").map((tag) => tag.trim()).filter(Boolean),
      cta_label: draft.ctaLabel,
      cta_url: draft.ctaUrl,
      status: draft.status,
      media: draft.media,
    });
    Object.assign(draft, {
      title: "",
      metaDescription: "",
      body: "",
      tags: "",
      ctaLabel: "",
      ctaUrl: "",
      status: "draft",
      media: [],
    });
    showComposer.value = false;
    await refreshContent();
    notice.value = "Feed item saved as Markdown and added to JSON Feed.";
  } catch (failure) {
    notice.value = "";
    error.value = message(failure);
  } finally {
    busy.value = false;
  }
}

async function scheduleItem(item: SocialFeedItem) {
  if (!selected.value || busy.value) return;
  const runAt = scheduleRunAt[item.id];
  const accounts = scheduleAccounts[item.id] || [];
  if (!runAt || !accounts.length) {
    error.value = "Choose a date/time and at least one account.";
    return;
  }
  busy.value = true;
  error.value = "";
  notice.value = "Creating uFlow task and queueing CogSend schedule…";
  try {
    const task = await socialAction<{ task: { source_id?: string } }>(
      selected.value.name,
      "feed-task",
      {
        feed_id: item.id,
        run_at: new Date(runAt).toISOString(),
        connection_ids: accounts,
      },
    );
    const snack = await queueCogsendSchedule({
      workspace: selected.value.name,
      feed_id: item.id,
      run_at: new Date(runAt).toISOString(),
      connection_ids: accounts,
      task_id: task.task.source_id || item.id,
    });
    notice.value = `Queued ${snack.id} for ${item.title}. Deliver it from Snackbar to create the CogSend draft.`;
  } catch (failure) {
    notice.value = "";
    error.value = message(failure);
  } finally {
    busy.value = false;
  }
}

function formatBytes(value: number): string {
  if (value < 1024) return `${value} B`;
  if (value < 1024 ** 2) return `${(value / 1024).toFixed(1)} KB`;
  return `${(value / 1024 ** 2).toFixed(1)} MB`;
}

function mediaIcon(mime: string): string {
  if (mime.startsWith("video/")) return "movie";
  if (mime.startsWith("audio/")) return "audio_file";
  if (mime === "application/pdf") return "picture_as_pdf";
  return "image";
}

function message(value: unknown): string {
  return value instanceof Error ? value.message : "The social workspace operation failed.";
}

onMounted(refresh);
</script>

<style scoped>
.social-dashboard, .social-dashboard__header, .social-dashboard__summary, .social-dashboard__composer { display: grid; gap: var(--usx-spacing-md); }
.social-dashboard { min-width: 0; }
.social-dashboard__header, .social-dashboard__toolbar, .social-dashboard__section-head,
.social-dashboard__actions, .social-dashboard__view-toggle, .social-dashboard__tags {
  display: flex; align-items: center; gap: var(--usx-spacing-sm); flex-wrap: wrap;
}
.social-dashboard__header, .social-dashboard__section-head { justify-content: space-between; }
.social-dashboard__header h1, .social-dashboard__header p, .social-dashboard__section-head h2,
.social-dashboard__section-head p, .social-dashboard__feed-copy h3, .social-dashboard__feed-copy p { margin: 0; }
.social-dashboard__workspace { display: grid; gap: 0.25rem; min-width: min(20rem, 100%); }
.social-dashboard :is(input, select, textarea) {
  box-sizing: border-box; min-width: 0; min-height: 2.5rem; padding: 0.5rem 0.75rem;
  color: var(--usx-color-on-surface); background: var(--usx-color-surface);
  border: 1px solid var(--usx-color-border); border-radius: var(--usx-radius-sm);
}
.social-dashboard textarea { resize: vertical; }
.social-dashboard__summary {
  grid-template-columns: minmax(16rem, 2fr) repeat(3, minmax(7rem, 1fr));
  padding: var(--usx-spacing-md); border: 1px solid var(--usx-color-border); border-radius: var(--usx-radius-md);
}
.social-dashboard__summary div { display: grid; gap: 0.25rem; }
.social-dashboard__summary span { color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-sm); }
.social-dashboard__setup-story {
  display: flex; align-items: center; justify-content: space-between; gap: 1rem;
  padding: var(--usx-spacing-md); border: 1px solid var(--usx-color-warning);
  border-radius: var(--usx-radius-md); background: var(--usx-color-surface);
}
.social-dashboard__setup-story > div { display: grid; gap: 0.25rem; }
.social-dashboard__setup-story span { color: var(--usx-color-on-surface-muted); }
.social-dashboard__section-tabs { display: flex; gap: var(--usx-spacing-xs); }
.social-dashboard__section-tab--active, .social-dashboard__view-toggle .is-active { color: var(--usx-color-primary); border-color: var(--usx-color-primary); }
.social-dashboard__media { display: grid; gap: var(--usx-spacing-sm); }
.social-dashboard__media--card { grid-template-columns: repeat(auto-fill, minmax(min(14rem, 100%), 1fr)); }
.social-dashboard__media-item {
  display: flex; min-width: 0; gap: var(--usx-spacing-sm); padding: var(--usx-spacing-sm);
  border: 1px solid var(--usx-color-border); border-radius: var(--usx-radius-md); background: var(--usx-color-surface);
}
.social-dashboard__media--card .social-dashboard__media-item { flex-direction: column; }
.social-dashboard__preview {
  display: grid; place-items: center; overflow: hidden; aspect-ratio: 16 / 9;
  color: var(--usx-color-on-surface-muted); background: var(--usx-color-surface-variant); border-radius: var(--usx-radius-sm);
}
.social-dashboard__media--list .social-dashboard__preview { width: 5rem; min-width: 5rem; aspect-ratio: 1; }
.social-dashboard__preview img { width: 100%; height: 100%; object-fit: cover; }
.social-dashboard__media-copy { display: grid; align-content: start; gap: 0.2rem; min-width: 0; flex: 1; }
.social-dashboard__media-copy > * { overflow-wrap: anywhere; }
.social-dashboard__media-copy span { color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-sm); }
.social-dashboard__badge, .social-dashboard__eyebrow {
  align-self: start; padding: 0.2rem 0.5rem; border-radius: var(--usx-radius-full);
  color: var(--usx-color-on-success); background: var(--usx-color-success); font-size: var(--usx-font-size-xs);
  text-transform: uppercase;
}
.social-dashboard__badge--local { color: var(--usx-color-on-warning); background: var(--usx-color-warning); }
.social-dashboard__composer, .social-dashboard__feed-item {
  padding: var(--usx-spacing-md); border: 1px solid var(--usx-color-border); border-radius: var(--usx-radius-md);
}
.social-dashboard__composer label { display: grid; gap: 0.35rem; }
.social-dashboard__composer-row { display: grid; grid-template-columns: 1fr 2fr 10rem; gap: var(--usx-spacing-sm); }
.social-dashboard__feed-list { display: grid; gap: var(--usx-spacing-sm); }
.social-dashboard__media-picks {
  display: grid; grid-template-columns: repeat(auto-fill, minmax(min(15rem, 100%), 1fr));
  gap: var(--usx-spacing-xs); margin: 0; padding: var(--usx-spacing-sm);
  border: 1px solid var(--usx-color-border); border-radius: var(--usx-radius-sm);
}
.social-dashboard__media-picks label {
  display: grid; grid-template-columns: auto 1fr; align-items: center; gap: 0 0.5rem;
}
.social-dashboard__media-picks input { min-height: auto; }
.social-dashboard__media-picks small { grid-column: 2; color: var(--usx-color-on-surface-muted); }
.social-dashboard__feed-item { display: flex; justify-content: space-between; gap: var(--usx-spacing-md); background: var(--usx-color-surface); }
.social-dashboard__feed-copy { display: grid; justify-items: start; gap: var(--usx-spacing-sm); min-width: 0; }
.social-dashboard__schedule { display: grid; gap: var(--usx-spacing-sm); width: 100%; padding-top: var(--usx-spacing-sm); border-top: 1px solid var(--usx-color-border); }
.social-dashboard__schedule label { display: grid; gap: 0.35rem; }
.social-dashboard__accounts { display: flex; flex-wrap: wrap; gap: var(--usx-spacing-sm); margin: 0; padding: var(--usx-spacing-sm); border: 1px solid var(--usx-color-border); border-radius: var(--usx-radius-sm); }
.social-dashboard__accounts label { display: inline-flex; align-items: center; gap: 0.4rem; }
.social-dashboard__accounts input { min-height: auto; }
.social-dashboard__accounts small, .social-dashboard__accounts p { color: var(--usx-color-on-surface-muted); margin: 0; }
.social-dashboard__feed-item code { color: var(--usx-color-on-surface-muted); overflow-wrap: anywhere; }
.social-dashboard__tags span { color: var(--usx-color-primary); font-size: var(--usx-font-size-sm); }
.social-dashboard__notice, .social-dashboard__warning, .social-dashboard__error, .social-dashboard__empty { margin: 0; }
.social-dashboard__error { color: var(--usx-color-danger); }
.social-dashboard__warning { color: var(--usx-color-warning); }
.social-dashboard__empty { grid-column: 1 / -1; color: var(--usx-color-on-surface-muted); }
@media (max-width: 720px) {
  .social-dashboard__setup-story { align-items: flex-start; flex-direction: column; }
  .social-dashboard__summary { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .social-dashboard__composer-row { grid-template-columns: 1fr; }
  .social-dashboard__feed-item { display: grid; }
}
</style>
