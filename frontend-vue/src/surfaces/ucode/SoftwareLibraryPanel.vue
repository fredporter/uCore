<template>
  <div class="software-library-layout">
    <section class="software-library-main" aria-labelledby="software-library-title">
      <header class="software-library-header">
        <div class="software-library-heading">
          <UIcon name="local_library" aria-hidden="true" />
          <h2 id="software-library-title">uCode Software Library</h2>
        </div>
        <button class="usx-btn software-library-refresh" :disabled="softwareLibraryLoading" @click="loadSoftwareLibrary"><UIcon name="refresh" aria-hidden="true" />{{ softwareLibraryLoading ? "Loading…" : "Refresh" }}</button>
      </header>
      <p v-if="softwareLibraryError" class="software-library-message software-library-message--error">{{ softwareLibraryError }}</p>
      <p v-else-if="softwareLibraryLoading" class="software-library-message">Loading curated capsules…</p>
      <template v-else>
        <div class="software-library-filters" aria-label="Filter software library">
          <label><span>Search</span><input v-model="softwareLibrarySearch" type="search" placeholder="Title, platform or treatment" aria-label="Search software titles" /></label>
          <label><span>Status</span><select v-model="softwareLibraryStatus" aria-label="Filter by readiness"><option value="all">All</option><option value="launchable">Launchable</option><option value="verified">Verified</option><option value="configured">Configured</option><option value="research">Research</option></select></label>
          <span class="software-library-result-count">{{ filteredSoftwareTitles.length }} title{{ filteredSoftwareTitles.length === 1 ? "" : "s" }}</span>
        </div>
        <div class="matrix-grid" role="listbox" aria-label="Curated software titles">
        <button v-for="title in filteredSoftwareTitles" :key="title.id" class="usx-btn matrix-card software-title-card" :class="{ selected: selectedSoftwareTitle?.id === title.id }" role="option" :aria-selected="selectedSoftwareTitle?.id === title.id" @click="selectSoftwareTitle(title.id)">
          <span class="software-title-card__top">
            <UIcon name="terminal" aria-hidden="true" />
            <span class="software-title-card__status" :class="`software-title-card__status--${title.status}`">{{ title.status }}</span>
          </span>
          <strong>{{ title.title }}</strong>
          <span>{{ title.year }} · {{ title.platform }}</span>
          <p>{{ title.summary }}</p>
          <span class="software-title-card__meta">{{ title.treatment }} · {{ title.lensCoverage }}</span>
        </button>
        <p v-if="filteredSoftwareTitles.length === 0" class="software-library-message">No capsules match these filters.</p>
      </div>
      </template>
    </section>
    <aside ref="softwareDetails" class="editor-sidebar software-library-sidebar" tabindex="-1" aria-label="Selected software capsule">
      <template v-if="selectedSoftwareTitle">
        <div class="sidebar-section">
          <h3 class="software-library-sidebar__title">{{ selectedSoftwareTitle.title }}</h3>
          <span class="sidebar-meta">{{ selectedSoftwareTitle.platform }} · {{ selectedSoftwareTitle.year }}</span>
          <p v-if="!selectedSoftwareTitle.launchable" class="sidebar-help"><strong>{{ selectedSoftwareTitle.launchBlockedReason || "This capsule is unavailable for launch." }}</strong></p>
          <p class="sidebar-help">{{ selectedSoftwareTitle.summary }}</p>
        </div>
        <div class="sidebar-section">
          <h4 class="sidebar-title">Capsule</h4>
          <dl class="software-capsule-facts">
            <div><dt>Treatment</dt><dd>{{ selectedSoftwareTitle.treatment }}</dd></div>
            <div><dt>Runtime</dt><dd>{{ selectedSoftwareTitle.runtime }}</dd></div>
            <div><dt>Media</dt><dd>{{ selectedSoftwareTitle.mediaPolicy }}</dd></div>
            <div><dt>LENS</dt><dd>{{ selectedSoftwareTitle.lensCoverage }}</dd></div>
          </dl>
        </div>
        <div class="sidebar-section">
          <h4 class="sidebar-title">SKINs</h4>
          <div class="software-chip-row"><span v-for="skin in selectedSoftwareTitle.skins" :key="skin" class="software-chip">{{ skin }}</span></div>
        </div>
        <div class="sidebar-section">
          <h4 class="sidebar-title">Input</h4>
          <div class="software-chip-row"><span v-for="control in selectedSoftwareTitle.controls" :key="control" class="software-chip">{{ control }}</span></div>
        </div>
        <div v-if="softwareTitleDetailLoading" class="sidebar-section"><p class="sidebar-help">Loading title record…</p></div>
        <template v-else-if="softwareTitleDetail">
          <div v-if="softwareTitleDetail.source?.available" class="sidebar-section">
            <h4 class="sidebar-title">Source</h4>
            <p class="sidebar-meta">{{ softwareTitleDetail.source.path }}</p>
            <button type="button" class="usx-btn software-reading-row" @click="readLibraryDocument(softwareTitleDetail.source.path, $event)">
              <UIcon name="menu_book" aria-hidden="true" /> Read source in reader
            </button>
            <details class="software-library-details">
              <summary>Preview</summary>
              <pre>{{ softwareSourcePreview }}</pre>
            </details>
          </div>
          <div v-if="softwareTitleDetail.learning.length" class="sidebar-section">
            <h4 class="sidebar-title">Learning notes · {{ softwareTitleDetail.learning.length }}</h4>
            <button
              v-for="document in softwareTitleDetail.learning"
              :key="document.path"
              type="button"
              class="usx-btn software-reading-row"
              @click="readLibraryDocument(document.path, $event)"
            >
              <UIcon name="article" aria-hidden="true" /> {{ readingLabel(document.path) }}
            </button>
          </div>
          <details v-if="softwareTitleDetail.evidence" class="sidebar-section software-library-details">
            <summary>Compatibility evidence</summary>
            <dl class="software-capsule-facts">
              <div><dt>Edition</dt><dd>{{ softwareTitleDetail.evidence.edition }}</dd></div>
              <div><dt>Engine</dt><dd>{{ softwareTitleDetail.evidence.engine }}</dd></div>
              <div><dt>Licence</dt><dd>{{ softwareTitleDetail.evidence.licence }}</dd></div>
            </dl>
            <code class="software-evidence-hash">{{ softwareTitleDetail.evidence.entrySha256 }}</code>
            <button type="button" class="usx-btn software-reading-row" @click="readLibraryDocument('compatibility-evidence', $event)">
              <UIcon name="fact_check" aria-hidden="true" /> Read evidence in reader
            </button>
          </details>
          <details v-if="softwareTitleDetail.media.policy === 'user-supplied'" open class="sidebar-section software-library-details software-media-guide">
            <summary>Media guide · {{ softwareTitleDetail.media.state }}</summary>
            <p>{{ softwareTitleDetail.media.licenceNotice }}</p>
            <ol><li>Choose an exact supported edition.</li><li>Verify its checksum locally.</li><li>Store the media inside its private capsule; uCode never redistributes it.</li></ol>
            <p>{{ softwareTitleDetail.media.nextStep }}</p>
            <span class="sidebar-meta">Accepted: {{ softwareTitleDetail.media.acceptedExtensions?.join(', ') || 'edition-specific' }}</span>
          </details>
        </template>
        <div class="sidebar-section software-library-launch">
          <div class="software-library-lifecycle">
            <button class="usx-btn" :disabled="softwareLifecycleLoading" @click="inspectSelectedCapsule('probe')">Probe</button>
            <button class="usx-btn" :disabled="softwareLifecycleLoading || !selectedSoftwareTitle.evidence" @click="inspectSelectedCapsule('verify')">Verify</button>
          </div>
          <button class="usx-btn usx-btn--primary" :disabled="!selectedSoftwareTitle.launchable || softwareLaunchLoading" @click="launchSelectedSoftware">{{ softwareLaunchLoading ? "Preparing…" : "Launch in Terminal" }}</button>
          <p v-if="softwareLifecycleMessage" class="sidebar-help" aria-live="polite">{{ softwareLifecycleMessage }}</p>
          <p v-if="softwareLaunchMessage" class="sidebar-help" aria-live="polite">{{ softwareLaunchMessage }}</p>
          <p v-if="!selectedSoftwareTitle.launchable && softwareTitleDetail?.media.policy !== 'user-supplied' && softwareTitleDetail?.media.nextStep" class="sidebar-help">{{ softwareTitleDetail.media.nextStep }}</p>
        </div>
      </template>
    </aside>
    <DocumentReaderDrawer
      v-if="readingDocument"
      :doc="readingDocument"
      :queue="readingReferences"
      :position="readingIndex"
      source-label="uCode Software Library"
      :allow-folder-navigation="false"
      @close="closeLibraryReader"
      @navigate="navigateLibraryReader"
    />
  </div>
</template>

<script setup lang="ts">
/**
 * Software Library — the panel the uCode Library tab mounts.
 *
 * It owns its catalogue, selection, detail fetches and probe/verify lifecycle. The one
 * thing it does not own is the terminal: launching emits `launch`, and the surface that
 * hosts the tab performs the handoff, because terminal state belongs there.
 */
import { computed, nextTick, ref } from "vue";
import UIcon from "../../skills/atoms/UIcon.vue";
import DocumentReaderDrawer from "../../skills/molecules/DocumentReaderDrawer.vue";
import { UCORE_API } from "../../api/base";
import {
  filterSoftwareTitles,
  previewSource,
  type SoftwareTitle,
  type SoftwareTitleDetail,
} from "./softwareLibrary";
import {
  buildLibraryReadingQueue,
  buildLibraryReadingReferences,
  type LibraryReadingDoc,
} from "./libraryReading";

const emit = defineEmits<{ (event: "launch", payload: { titleId: string; title: string }): void }>();

const softwareTitles = ref<SoftwareTitle[]>([]);
const selectedSoftwareTitleId = ref<string | null>(null);
const softwareLibrarySearch = ref("");
const softwareLibraryStatus = ref("all");
const softwareLibraryLoading = ref(false);
const softwareLibraryError = ref<string | null>(null);
const softwareLaunchLoading = ref(false);
const softwareLaunchMessage = ref<string | null>(null);
const softwareLifecycleLoading = ref(false);
const softwareLifecycleMessage = ref<string | null>(null);
const softwareTitleDetail = ref<SoftwareTitleDetail | null>(null);
const softwareTitleDetailLoading = ref(false);

const readingQueue = ref<LibraryReadingDoc[]>([]);
const readingIndex = ref(0);
const readingDocument = computed<LibraryReadingDoc | null>(
  () => readingQueue.value[readingIndex.value] ?? null,
);
const readingReferences = computed(() => buildLibraryReadingReferences(readingQueue.value));
let readingOpener: HTMLElement | null = null;

const selectedSoftwareTitle = computed(() =>
  softwareTitles.value.find((title) => title.id === selectedSoftwareTitleId.value) ??
  softwareTitles.value[0] ??
  null,
);
const filteredSoftwareTitles = computed(() =>
  filterSoftwareTitles(softwareTitles.value, {
    search: softwareLibrarySearch.value,
    status: softwareLibraryStatus.value,
  }),
);
const softwareSourcePreview = computed(() => previewSource(softwareTitleDetail.value?.source?.text || ""));

const softwareDetails = ref<HTMLElement>();

function selectSoftwareTitle(titleId: string): void {
  selectedSoftwareTitleId.value = titleId;
  softwareLaunchMessage.value = null;
  softwareLifecycleMessage.value = null;
  void loadSoftwareTitleDetail(titleId);
  if (window.matchMedia("(max-width: 50em)").matches) {
    void nextTick(() => {
      softwareDetails.value?.scrollIntoView({ block: "start" });
      softwareDetails.value?.focus({ preventScroll: true });
    });
  }
}

function readingLabel(path: string): string {
  const name = path.split("/").pop() || path;
  return name
    .replace(/\.(md|txt|json)$/i, "")
    .replace(/[-_]+/g, " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function readLibraryDocument(key: string, event?: Event): void {
  const queue = buildLibraryReadingQueue(softwareTitleDetail.value);
  const index = queue.findIndex((document) => document.key === key);
  if (index < 0) return;
  readingOpener = (event?.currentTarget as HTMLElement | null) ?? null;
  readingQueue.value = queue;
  readingIndex.value = index;
}

function navigateLibraryReader(offset: number): void {
  const next = readingIndex.value + offset;
  if (next < 0 || next >= readingQueue.value.length) return;
  readingIndex.value = next;
}

function closeLibraryReader(): void {
  readingQueue.value = [];
  readingIndex.value = 0;
  void nextTick(() => readingOpener?.focus());
}

async function loadSoftwareTitleDetail(titleId: string): Promise<void> {
  softwareTitleDetailLoading.value = true;
  softwareTitleDetail.value = null;
  try {
    const response = await fetch(`${UCORE_API}/api/ucode/library/${encodeURIComponent(titleId)}`);
    if (!response.ok) throw new Error(`Title API returned ${response.status}`);
    const payload = await response.json() as SoftwareTitleDetail;
    if (payload.format !== "ucode-library-title/1") throw new Error("Unsupported title record");
    if (selectedSoftwareTitleId.value === titleId) softwareTitleDetail.value = payload;
  } catch (error) {
    if (selectedSoftwareTitleId.value === titleId) {
      softwareLifecycleMessage.value = error instanceof Error ? error.message : String(error);
    }
  } finally {
    if (selectedSoftwareTitleId.value === titleId) softwareTitleDetailLoading.value = false;
  }
}

async function inspectSelectedCapsule(action: "probe" | "verify"): Promise<void> {
  const title = selectedSoftwareTitle.value;
  if (!title) return;
  softwareLifecycleLoading.value = true;
  softwareLifecycleMessage.value = null;
  try {
    const response = await fetch(
      `${UCORE_API}/api/ucode/library/${encodeURIComponent(title.id)}/${action}`,
      { method: "POST" },
    );
    const payload = await response.json() as { state?: string; verified?: boolean; engine?: string; reason?: string };
    if (action === "verify") {
      softwareLifecycleMessage.value = payload.verified
        ? `Verified · ${payload.engine || title.runtime}`
        : payload.reason || "Compatibility evidence did not verify.";
    } else {
      softwareLifecycleMessage.value = payload.state === "available"
        ? `Available · ${title.runtime}${title.launchBlockedReason ? ` · ${title.launchBlockedReason}` : ""}`
        : payload.reason || "Capsule runtime is unavailable.";
    }
  } catch (error) {
    softwareLifecycleMessage.value = error instanceof Error ? error.message : String(error);
  } finally {
    softwareLifecycleLoading.value = false;
  }
}

async function loadSoftwareLibrary(): Promise<void> {
  softwareLibraryLoading.value = true;
  softwareLibraryError.value = null;
  try {
    const infoResponse = await fetch(`${UCORE_API}/api/ucode/info`);
    if (infoResponse.status === 404) {
      throw new Error("The running backend predates this uCode build. Restart uCore, then refresh the Library.");
    }
    if (!infoResponse.ok) throw new Error(`uCode runtime check returned ${infoResponse.status}`);
    const runtimeInfo = await infoResponse.json() as { format?: string; capabilities?: string[] };
    if (
      runtimeInfo.format !== "ucode-runtime/1" ||
      !runtimeInfo.capabilities?.includes("software-library.title-detail")
    ) {
      throw new Error("The running backend does not support this Software Library contract. Update or restart uCore.");
    }
    const response = await fetch(`${UCORE_API}/api/ucode/library`);
    if (!response.ok) throw new Error(`Library API returned ${response.status}`);
    const payload = await response.json() as { format?: string; titles?: SoftwareTitle[] };
    if (payload.format !== "ucode-library/1" || !Array.isArray(payload.titles)) {
      throw new Error("Library API returned an unsupported catalogue");
    }
    softwareTitles.value = payload.titles;
    if (!selectedSoftwareTitleId.value || !softwareTitles.value.some((title) => title.id === selectedSoftwareTitleId.value)) {
      selectedSoftwareTitleId.value = softwareTitles.value[0]?.id ?? null;
    }
    if (selectedSoftwareTitleId.value) void loadSoftwareTitleDetail(selectedSoftwareTitleId.value);
  } catch (error) {
    softwareLibraryError.value = error instanceof Error ? error.message : String(error);
  } finally {
    softwareLibraryLoading.value = false;
  }
}

async function launchSelectedSoftware(): Promise<void> {
  const title = selectedSoftwareTitle.value;
  if (!title || !title.launchable) return;
  softwareLaunchLoading.value = true;
  softwareLaunchMessage.value = null;
  try {
    const response = await fetch(`${UCORE_API}/api/ucode/library/${encodeURIComponent(title.id)}/launch`, { method: "POST" });
    const payload = await response.json() as { launchable?: boolean; protocol?: string; session?: string; titleId?: string; reason?: string };
    if (!response.ok || !payload.launchable || payload.protocol !== "ucode-session/1" || payload.session !== "capsule" || !payload.titleId) {
      throw new Error(payload.reason || `Launch API returned ${response.status}`);
    }
    softwareLaunchMessage.value = `Opening ${title.title} in Terminal…`;
    emit("launch", { titleId: payload.titleId, title: title.title });
  } catch (error) {
    softwareLaunchMessage.value = error instanceof Error ? error.message : String(error);
  } finally {
    softwareLaunchLoading.value = false;
  }
}

void loadSoftwareLibrary();

</script>

<style scoped>
.software-library-layout {
  flex: 1;
  min-width: 0;
  min-height: 0;
  display: flex;
  overflow: hidden;
  background: var(--gridcore-color-background);
}
.software-library-main {
  flex: 1;
  min-width: 0;
  overflow-y: auto;
  padding: clamp(1rem, 3vw, 2.5rem);
}
.software-library-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--gridcore-space-md);
  margin-bottom: var(--gridcore-space-lg);
}
.software-library-header h2 {
  margin: var(--gridcore-space-xs) 0 0;
  color: var(--gridcore-color-text);
  font-size: clamp(1.25rem, 2.5vw, 2rem);
}
.software-library-refresh {
  flex: 0 0 auto;
}
.software-library-filters {
  display: grid;
  grid-template-columns: minmax(12rem, 1fr) minmax(9rem, 0.4fr) auto;
  align-items: end;
  gap: var(--gridcore-space-sm);
  margin-bottom: var(--gridcore-space-md);
}
.software-library-filters label {
  display: flex;
  flex-direction: column;
  gap: var(--gridcore-space-xs);
  color: var(--gridcore-color-text-muted);
  font: var(--gridcore-font-size-xs) var(--gridcore-font-family-mono);
  text-transform: uppercase;
}
.software-library-filters input,
.software-library-filters select {
  min-height: 2.35rem;
  padding: 0 var(--gridcore-space-sm);
  color: var(--gridcore-color-text);
  background: var(--gridcore-color-background-alt);
  border: var(--gridcore-border);
  border-radius: 0;
  font: var(--gridcore-font-size-sm) var(--gridcore-font-family-mono);
}
.software-library-result-count {
  padding-bottom: 0.6rem;
  color: var(--gridcore-color-text-muted);
  font: var(--gridcore-font-size-xs) var(--gridcore-font-family-mono);
  white-space: nowrap;
}
.software-title-card {
  align-items: flex-start;
  gap: var(--usx-spacing-xs);
  color: var(--usx-color-on-surface);
  text-align: left;
  white-space: normal;
  margin: 0;
}
.software-title-card__top,
.software-library-heading {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-sm);
}
.software-title-card__top {
  width: 100%;
  justify-content: space-between;
}
.software-title-card__top > .u-icon {
  padding: var(--usx-spacing-xs);
  border-radius: var(--usx-radius-sm);
  color: var(--usx-color-primary);
  background: color-mix(in srgb, var(--usx-color-primary) 12%, transparent);
}
.software-title-card:hover,
.software-title-card:focus-visible,
.software-title-card.selected {
  border-color: var(--gridcore-color-primary);
}
.software-title-card.selected {
  box-shadow: inset 0 0 0 1px var(--gridcore-color-primary);
}
.software-title-card strong {
  font-size: var(--gridcore-font-size-lg);
}
.software-title-card p {
  margin: var(--gridcore-space-xs) 0;
  color: var(--gridcore-color-text-muted);
  line-height: 1.45;
}
.software-title-card__status {
  padding: 0.15rem 0.45rem;
  color: var(--gridcore-color-text-muted);
  border: var(--gridcore-border);
  font: var(--gridcore-font-size-xs) var(--gridcore-font-family-mono);
  text-transform: uppercase;
}
.software-title-card__status--configured,
.software-title-card__status--verified,
.software-title-card__status--enhanced,
.software-title-card__status--release {
  color: var(--gridcore-color-primary);
  border-color: var(--gridcore-color-primary);
}
.software-title-card__meta,
.software-library-message {
  color: var(--gridcore-color-text-muted);
  font: var(--gridcore-font-size-xs) var(--gridcore-font-family-mono);
}
.software-library-message--error {
  color: var(--gridcore-color-danger);
}
.software-library-sidebar__title {
  margin: 0;
  color: var(--gridcore-color-text);
}
.software-library-sidebar {
  flex: 0 0 var(--gridcore-sidebar-width, 280px);
  inline-size: var(--gridcore-sidebar-width, 280px);
  max-inline-size: 100%;
  min-width: 0;
  overflow-x: hidden;
  box-sizing: border-box;
  padding: var(--usx-spacing-md);
  border-inline-start: var(--usx-border-width) solid var(--usx-color-border);
  background: var(--usx-color-surface);
}
.software-library-sidebar :is(p, dd, code, .usx-btn) {
  overflow-wrap: anywhere;
}
.software-reading-row {
  inline-size: 100%;
  justify-content: flex-start;
  text-align: start;
  white-space: normal;
}
.software-capsule-facts {
  display: flex;
  flex-direction: column;
  gap: var(--gridcore-space-xs);
  margin: 0;
}
.software-capsule-facts div {
  display: flex;
  justify-content: space-between;
  gap: var(--gridcore-space-sm);
  border-bottom: var(--gridcore-border);
  padding-bottom: var(--gridcore-space-xs);
}
.software-capsule-facts dt {
  color: var(--gridcore-color-text-muted);
}
.software-capsule-facts dd {
  margin: 0;
  color: var(--gridcore-color-text);
  text-align: right;
}
.software-chip-row {
  display: flex;
  flex-wrap: wrap;
  gap: var(--gridcore-space-xs);
}
.software-chip {
  padding: 0.2rem 0.4rem;
  color: var(--gridcore-color-text-muted);
  background: var(--gridcore-color-background-alt);
  border: var(--gridcore-border);
  font-size: var(--gridcore-font-size-xs);
}
.software-library-launch {
  margin-top: auto;
}
.software-library-lifecycle {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--gridcore-space-xs);
}
.software-library-details {
  padding: var(--gridcore-space-sm) 0;
}
.software-library-details summary {
  color: var(--gridcore-color-text);
  cursor: pointer;
  font: var(--gridcore-font-size-xs) var(--gridcore-font-family-mono);
  text-transform: uppercase;
}
.software-library-details pre {
  max-height: 18rem;
  margin: var(--gridcore-space-sm) 0 0;
  padding: var(--gridcore-space-sm);
  overflow: auto;
  color: var(--gridcore-color-text-muted);
  background: var(--gridcore-color-background-alt);
  border: var(--gridcore-border);
  font: 0.7rem/1.45 var(--gridcore-font-family-mono);
  white-space: pre-wrap;
}
.software-library-details article + article {
  margin-top: var(--gridcore-space-md);
}
.software-evidence-hash {
  display: block;
  margin-top: var(--gridcore-space-sm);
  overflow-wrap: anywhere;
  color: var(--gridcore-color-text-muted);
  font-size: 0.65rem;
}
.software-media-guide p,
.software-media-guide ol {
  color: var(--gridcore-color-text-muted);
  font-size: var(--gridcore-font-size-xs);
  line-height: 1.45;
}
@media (max-width: 50em) {
  .software-library-layout {
    flex-direction: column;
    overflow-y: auto;
  }
  .software-library-main {
    flex: none;
    overflow: visible;
  }
  .software-library-sidebar {
    flex: 0 0 auto;
    inline-size: 100%;
    max-height: none;
    border-inline-start: none;
    border-block-start: var(--gridcore-border);
  }
  .software-library-filters {
    grid-template-columns: 1fr;
  }
  .software-library-result-count {
    padding-bottom: 0;
  }
}
</style>
