<template>
  <div class="surface" :class="{ 'surface--tab-nav-vertical': !embedded && shell.tabOrientation === 'vertical', 'browserui--workflow': embedded && !queueOnly, 'browserui--queue': queueOnly }">
    <SurfaceTabNav v-if="!embedded" :model-value="activeTab" :tabs="TABS" :orientation="shell.tabOrientation" @update:model-value="selectTab" @toggle-orientation="shell.toggleTabOrientation()" />

    <slot />
    <div class="surface__content browserui-shell">
      <div v-if="activeTab === 'cards'" class="browserui-body">
        <section class="browserui-canvas">
          <header class="browserui-zen">
            <div class="browserui-zen__mark"><UIcon name="travel_explore" /></div>
            <h1>What are you exploring?</h1>
            <p>Search the web and your saved research.</p>
            <div class="browserui-zen__search">
              <UInput v-model="searchQuery" placeholder="Search vaults, knowledge, and the web…" icon="search" @enter="runResearchSearch" />
              <button
                type="button"
                class="usx-btn browserui-zen__safari-btn"
                title="Intake active tab from Safari"
                :disabled="safariIntaking"
                @click="intakeFromSafari"
              >
                <UIcon :name="safariIntaking ? 'sync' : 'open_in_browser'" />
                <span>Safari Tab</span>
              </button>
              <button v-if="hasActiveFilters" class="usx-btn browserui-zen__clear" @click="resetControls" aria-label="Clear search">
                <UIcon name="close" />
              </button>
              <button class="usx-btn usx-btn--primary browserui-zen__submit" :disabled="researchSearching || !searchQuery.trim()" @click="runResearchSearch" aria-label="Search collections and web">
                <UIcon :name="researchSearching ? 'sync' : 'arrow_forward'" />
              </button>
            </div>

            <!-- Grounded Research Briefing Box -->
            <div v-if="groundedResult" class="browserui-grounded-box">
              <div class="browserui-grounded-header">
                <div class="browserui-grounded-title">
                  <UIcon name="auto_awesome" />
                  <strong>Research synthesis</strong>
                  <span v-if="groundedResult.live_grounded" class="browserui-grounded-live">Web sources retrieved</span>
                </div>
                <div class="browserui-grounded-actions">
                  <button
                    type="button"
                    class="usx-btn usx-btn--sm usx-btn--secondary"
                    :disabled="exportingNotes"
                    @click="exportSynthesisToNotes"
                  >
                    <UIcon :name="exportingNotes ? 'sync' : 'note_alt'" />
                    <span>{{ exportingNotes ? "Exporting…" : "Export to Notes" }}</span>
                  </button>
                  <button type="button" class="usx-btn usx-btn--sm usx-btn--primary" @click="saveGroundedToBinder">
                    <UIcon name="folder_special" /> Save Dossier to Binder
                  </button>
                </div>
              </div>
              <p class="browserui-grounded-summary">{{ groundedResult.summary }}</p>
              <div v-if="groundedResult.citations && groundedResult.citations.length" class="browserui-grounded-citations">
                <span class="browserui-grounded-citations-label">Sources:</span>
                <a
                  v-for="cite in groundedResult.citations"
                  :key="cite.index"
                  :href="cite.uri"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="browserui-citation-pill"
                  :title="cite.snippet"
                >
                  [{{ cite.index }}] {{ cite.title }}
                </a>
              </div>
            </div>

            <p v-if="researchNotice" class="browserui-zen__notice">{{ researchNotice }}</p>
            <div v-if="allTags.length" class="browserui-pillrail" aria-label="Topics">
              <button
                v-for="tag in allTags"
                :key="tag"
                class="usx-btn usx-btn--ghost browserui-pill"
                :class="{ 'browserui-pill--active': selectedTags.includes(tag) }"
                @click="toggleTagFilter(tag)"
              >{{ tag }}</button>
            </div>
            <div v-if="batchSelected.length" class="browserui-zen__selection">
              <span>{{ batchSelected.length }} selected</span>
              <button class="usx-btn" @click="batchResearch"><UIcon name="auto_awesome" /> Enrich</button>
              <button class="usx-btn usx-btn--primary" @click="compileSelectionToBinder"><UIcon name="folder_special" /> Compile Binder</button>
              <button class="usx-btn" disabled title="Feed linking is scaffolded for the next workflow contract"><UIcon name="rss_feed" /> Link Feed</button>
            </div>
          </header>

          <div v-if="displayedGroups.length === 0" class="browserui-empty">
            <UIcon name="filter_alt_off" />
            <h3>{{ stacks.length ? "No cards match the current filters" : "No research cards yet" }}</h3>
            <p>{{ stacks.length ? "Try clearing filters or adjusting search/group settings." : "Save research to your vault or add a bookmark to begin." }}</p>
            <button class="usx-btn" @click="resetControls">
              <UIcon name="refresh" /> Reset filters
            </button>
          </div>

          <div v-else class="browserui-results">
            <template v-for="column in displayedGroups" :key="column.id">
              <header class="browserui-column__header">
                <div class="browserui-column__title">
                  <UIcon :name="column.icon" />
                  <h3>{{ column.title }}</h3>
                </div>
                <span class="browserui-column__count">{{ column.items.length }}</span>
              </header>

              <div
                class="browserui-column__cards"
                :class="{
                  'browserui-column__cards--stacked': density === 'stacked',
                  'browserui-column__cards--comfortable': density === 'comfortable',
                }"
              >
                <article
                  v-for="card in column.items"
                  :key="`${column.id}-${card.id}`"
                  class="browserui-card"
                  :class="{
                    'browserui-card--active': selectedCard?.id === card.id,
                    'browserui-card--selected': batchSelected.includes(card.id),
                  }"
                  @click="selectCard(card)"
                >
                  <div class="browserui-card__top">
                    <input
                      type="checkbox"
                      class="browserui-card__check"
                      :checked="batchSelected.includes(card.id)"
                      @click.stop
                      @change="toggleBatch(card.id, $event)"
                    />
                    <span
                      v-if="card.score !== undefined"
                      class="browserui-card__score"
                      :class="scoreColor(card.score)"
                    >
                      {{ card.score }}
                    </span>
                    <span class="browserui-card__title">{{ card.title }}</span>
                  </div>

                  <p class="browserui-card__desc">{{ card.description }}</p>

                  <div class="browserui-card__tags">
                    <span v-for="tag in card.tags" :key="`${card.id}-${tag}`" class="browserui-card__tag">
                      {{ tag }}
                    </span>
                    <span
                      v-for="group in card.groups || []"
                      :key="`${card.id}-group-${group}`"
                      class="browserui-card__tag browserui-card__tag--group"
                    >
                      @{{ group }}
                    </span>
                  </div>

                  <div class="browserui-card__actions">
                    <button class="usx-btn usx-btn--sm" @click.stop="handleResearchCard(card)">
                      Research
                    </button>
                    <button class="usx-btn usx-btn--sm" @click.stop="enhanceCard(card)">
                      Enhance
                    </button>
                  </div>
                </article>
              </div>
            </template>
          </div>
        </section>

        <aside v-if="selectedCard" class="browserui-editor">
          <PreviewTab
            v-if="editorMode === 'preview'"
            :content="editorContent"
            :meta="editorMeta"
            @edit="editorMode = 'edit'"
            @chatui="sendToChatUI"
          />
          <EditTab
            v-else
            :content="editorContent"
            :title="selectedCard?.title"
            :tags="selectedCard?.tags"
            :binder="selectedCard?.binder"
            @preview="editorMode = 'preview'"
            @save="saveToBinder"
          />
          <button class="usx-btn usx-btn--ghost browserui-editor-close" aria-label="Close editor" @click="closeEditor">
            <UIcon name="close" />
          </button>
        </aside>
      </div>




      <p v-if="queueOnly && researchNotice" role="status">{{ researchNotice }}</p>
      <ResearchDashboard
        v-if="activeTab === 'dashboard'"
        :jobs="researchJobs"
        :inline="queueOnly"
        :gaps="researchGaps"
        @approve="approveJob"
        @cancel="cancelResearchJob"
        @retry="retryResearchJob"
        @startResearch="startResearchJob"
        @fillGap="fillResearchGap"
      />
    </div>
  </div>
</template>


<script setup lang="ts">
import { SNACKBAR_BASE as API_BASE } from "../../api/base"
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { usePolling } from "../../composables/usePolling"
import { useRoute, useRouter } from "vue-router"
import UInput from "../../skills/atoms/UInput.vue"
import UIcon from "../../skills/atoms/UIcon.vue"
import PreviewTab from "./panels/PreviewTab.vue"
import EditTab from "./panels/EditTab.vue"
import SurfaceTabNav from "../../skills/molecules/SurfaceTabNav.vue"
import { useShellStore } from "../../stores/shell"
import ResearchDashboard from "./panels/ResearchDashboard.vue"
import BananaStudio from "./panels/BananaStudio.vue"
import { useChatStore } from "../../stores/chat"
import { useWorkspaceStore } from "../../stores/workspace"
import { useWorkflowStore } from "../../stores/workflow"
import {
  fetchScrape,
  listResearchGaps,
  listResearchJobs,
  searchResearch,
  searchGrounded,
  startResearch,
  getActiveSafariTab,
  exportToAppleNotes,
  type GroundedSearchResult,
} from "./ApiBridge"
import { ucoreApi } from "../../api/client"


interface StackItem {
  id: string
  title: string
  url?: string
  description: string
  tags: string[]
  score?: number
  binder?: string
  groups?: string[]
}

interface Stack {
  id: string
  title: string
  icon: string
  items: StackItem[]
}

interface DisplayCard extends StackItem {
  stackId: string
  stackTitle: string
  stackIcon: string
}

interface DisplayGroup {
  id: string
  title: string
  icon: string
  items: DisplayCard[]
}

interface KnowledgeDocument {
  id: string
  title: string
  rel_path?: string
  workspace_id?: string
  source?: string
  permissions?: string
}

const SESSION_KEY = "browserui-session-v3"

const router = useRouter()
const route = useRoute()
const wf = useWorkflowStore()
const workspace = useWorkspaceStore()
const chat = useChatStore()

const props = defineProps<{ embedded?: boolean; queueOnly?: boolean; binderId?: string; missionId?: string }>()
// Research Binder: explicit binderId wins. With a mission but no binderId the
// Binder is left empty so the backend resolves the mission's result Binder at
// save time — never pre-empted by the literal "research" fallback (F10).
// Only with neither is "research" the fallback, and then only for
// dossier/note saves (research-job starts pass an empty binder below).
const researchBinder = computed(() => props.binderId || (props.missionId ? "" : "research"))
const sessionKey = computed(() => props.binderId ? `${SESSION_KEY}:binder:${props.binderId}` : SESSION_KEY)
const activeTab = ref<"cards" | "dashboard" | "studio">(props.queueOnly ? "dashboard" : "cards")
const searchQuery = ref("")
const researchSearching = ref(false)

function navigateToWiki() {
  router.push({ path: "/documentation", query: { tab: "wiki" } })
}
const researchNotice = ref("")
const groundedResult = ref<GroundedSearchResult | null>(null)
const safariIntaking = ref(false)
const exportingNotes = ref(false)

const selectedCard = ref<DisplayCard | null>(null)
const editorMode = ref<"preview" | "edit">("preview")
const editorContent = ref("")
const editorMeta = ref<{ source?: string; score?: number; tags?: string[]; title?: string }>({})

const sortKey = ref<"relevance" | "score" | "title">("relevance")
const groupBy = ref<"stack" | "topic" | "score" | "custom">("stack")
const density = ref<"stacked" | "comfortable">("stacked")
const selectedTags = ref<string[]>([])

const newTag = ref("")
const newGroup = ref("")
const customTopics = ref<string[]>([])
const customGroups = ref<string[]>([])

const stacks = ref<Stack[]>([])
const researchJobs = ref<any[]>([])
const researchGaps = ref<any[]>([])
const researchContent = ref<Record<string, string>>({})
const batchSelected = ref<string[]>([])
const sessionCardMeta = ref<Record<string, { tags: string[]; groups: string[] }>>({})

const shell = useShellStore()
const TABS = [
  { id: "cards", label: "Cards", icon: "dashboard" },
  { id: "dashboard", label: "Queue", icon: "science" },
  { id: "knowledge", label: "Knowledge", icon: "auto_stories" },
]

function selectTab(tab: string) {
  if (tab === "studio") { void router.push('/ucode-plus'); return; }
  if (tab === "knowledge") navigateToWiki()
  else if (tab === "cards" || tab === "studio" || tab === "dashboard") activeTab.value = tab
}

function normalizeTag(value: string): string {
  const cleaned = value.trim().toLowerCase().replace(/\s+/g, "-")
  if (!cleaned) return ""
  return cleaned.startsWith("#") ? cleaned : `#${cleaned}`
}

function normalizeGroup(value: string): string {
  return value.trim().replace(/\s+/g, " ")
}

function scoreColor(score: number | undefined): string {
  if (score === undefined) return ""
  if (score >= 4) return "browserui-score--high"
  if (score >= 2) return "browserui-score--mid"
  return "browserui-score--low"
}

function flattenCards(): DisplayCard[] {
  return stacks.value.flatMap((stack) =>
    stack.items.map((item) => ({
      ...item,
      groups: item.groups || [],
      stackId: stack.id,
      stackTitle: stack.title,
      stackIcon: stack.icon,
    })),
  )
}

const allTags = computed(() => {
  const tags = new Set<string>(customTopics.value)
  for (const card of flattenCards()) {
    for (const tag of card.tags) tags.add(tag)
  }
  return [...tags].sort((a, b) => a.localeCompare(b))
})

function pruneSelectedTags() {
  if (selectedTags.value.length === 0) return
  const available = new Set(allTags.value)
  selectedTags.value = selectedTags.value.filter((tag) => available.has(tag))
}

function relevanceScore(card: DisplayCard, q: string): number {
  if (!q) return card.score ?? 0
  let score = 0
  const query = q.toLowerCase()
  if (card.title.toLowerCase().includes(query)) score += 5
  if (card.description.toLowerCase().includes(query)) score += 3
  if (card.tags.some((tag) => tag.toLowerCase().includes(query))) score += 2
  return score + (card.score ?? 0)
}

const filteredSortedCards = computed(() => {
  const q = searchQuery.value.trim().toLowerCase()
  const activeTagFilters = selectedTags.value

  const filtered = flattenCards().filter((card) => {
    const matchesTag = activeTagFilters.length === 0 || activeTagFilters.some((tag) => card.tags.includes(tag))
    const matchesQuery =
      !q ||
      card.title.toLowerCase().includes(q) ||
      card.description.toLowerCase().includes(q) ||
      card.tags.some((tag) => tag.toLowerCase().includes(q)) ||
      (card.groups || []).some((group) => group.toLowerCase().includes(q))
    return matchesTag && matchesQuery
  })

  filtered.sort((a, b) => {
    if (sortKey.value === "score") return (b.score ?? 0) - (a.score ?? 0)
    if (sortKey.value === "title") return a.title.localeCompare(b.title)
    return relevanceScore(b, q) - relevanceScore(a, q)
  })

  return filtered
})

const displayedGroups = computed<DisplayGroup[]>(() => {
  const cards = filteredSortedCards.value
  const map = new Map<string, DisplayGroup>()

  const addToGroup = (id: string, title: string, icon: string, card: DisplayCard) => {
    const existing = map.get(id)
    if (existing) {
      existing.items.push(card)
      return
    }
    map.set(id, { id, title, icon, items: [card] })
  }

  for (const card of cards) {
    if (groupBy.value === "stack") {
      addToGroup(card.stackId, card.stackTitle, card.stackIcon, card)
      continue
    }

    if (groupBy.value === "topic") {
      const tags = card.tags.length ? card.tags : ["#untagged"]
      for (const tag of tags) addToGroup(`topic-${tag}`, tag, "sell", card)
      continue
    }

    if (groupBy.value === "score") {
      if ((card.score ?? -1) >= 4) addToGroup("score-high", "High Score", "trending_up", card)
      else if ((card.score ?? -1) >= 2) addToGroup("score-mid", "Mid Score", "equalizer", card)
      else if ((card.score ?? -1) >= 0) addToGroup("score-low", "Low Score", "south", card)
      else addToGroup("score-unrated", "Unrated", "help", card)
      continue
    }

    const groups = card.groups && card.groups.length ? card.groups : ["Ungrouped"]
    for (const group of groups) addToGroup(`group-${group}`, group, "folder", card)
  }

  return [...map.values()].sort((a, b) => b.items.length - a.items.length || a.title.localeCompare(b.title))
})

const hasActiveFilters = computed(() => {
  return (
    searchQuery.value.trim().length > 0 ||
    selectedTags.value.length > 0 ||
    sortKey.value !== "relevance" ||
    groupBy.value !== "stack"
  )
})

function toggleBatch(id: string, event: Event) {
  const checked = (event.target as HTMLInputElement).checked
  if (checked) {
    batchSelected.value = [...new Set([...batchSelected.value, id])]
  } else {
    batchSelected.value = batchSelected.value.filter((existing) => existing !== id)
  }
}

function mutateSelectedCards(mutator: (item: StackItem) => StackItem) {
  if (batchSelected.value.length === 0) return
  const selected = new Set(batchSelected.value)
  stacks.value = stacks.value.map((stack) => ({
    ...stack,
    items: stack.items.map((item) => (selected.has(item.id) ? mutator(item) : item)),
  }))
}

function toggleTagFilter(tag: string) {
  if (selectedTags.value.includes(tag)) {
    selectedTags.value = selectedTags.value.filter((t) => t !== tag)
    return
  }
  selectedTags.value = [...selectedTags.value, tag]
}

function addTagToSelection() {
  const tag = normalizeTag(newTag.value)
  if (!tag) return

  if (!customTopics.value.includes(tag)) {
    customTopics.value = [...customTopics.value, tag]
  }

  mutateSelectedCards((item) => {
    const tags = item.tags.includes(tag) ? item.tags : [...item.tags, tag]
    return { ...item, tags }
  })

  newTag.value = ""
}

function addGroupToSelection() {
  const group = normalizeGroup(newGroup.value)
  if (!group) return

  if (!customGroups.value.includes(group)) {
    customGroups.value = [...customGroups.value, group]
  }

  mutateSelectedCards((item) => {
    const groups = item.groups || []
    const nextGroups = groups.includes(group) ? groups : [...groups, group]
    return { ...item, groups: nextGroups }
  })

  newGroup.value = ""
}

function selectCard(card: DisplayCard) {
  selectedCard.value = card
  editorContent.value = researchContent.value[card.id] || card.description
  editorMeta.value = { source: card.url, score: card.score, tags: card.tags, title: card.title }
}

function closeEditor() {
  selectedCard.value = null
  editorMode.value = "preview"
}

function resetControls() {
  searchQuery.value = ""
  selectedTags.value = []
  sortKey.value = "relevance"
  groupBy.value = "stack"
  batchSelected.value = []
}

function applySessionMeta() {
  if (!Object.keys(sessionCardMeta.value).length) return
  stacks.value = stacks.value.map((stack) => ({
    ...stack,
    items: stack.items.map((item) => {
      const saved = sessionCardMeta.value[item.id]
      if (!saved) return { ...item, groups: item.groups || [] }
      return {
        ...item,
        tags: saved.tags.length ? saved.tags : item.tags,
        groups: saved.groups,
      }
    }),
  }))
}

async function fetchKnowledgeStacks(): Promise<Stack[]> {
  try {
    const res = await fetch(`${API_BASE}/api/knowledge/documents`, {
      signal: AbortSignal.timeout(5000),
    })
    if (!res.ok) return []
    const data = await res.json()
    const documents: KnowledgeDocument[] = Array.isArray(data?.documents) ? data.documents : []
    const byWorkspace = new Map<string, StackItem[]>()
    for (const document of documents) {
      const workspace = document.workspace_id || document.source || "knowledge"
      const items = byWorkspace.get(workspace) || []
      items.push({
        id: document.id,
        title: document.title || document.rel_path || "Untitled note",
        description: document.rel_path || "Markdown knowledge note",
        tags: ["#knowledge", normalizeTag(workspace), normalizeTag(document.permissions || "read")],
        groups: [workspace],
      })
      byWorkspace.set(workspace, items)
    }
    return [...byWorkspace.entries()].map(([workspace, items]) => ({
      id: `knowledge-${workspace}`,
      title: workspace === "main" ? "Main Vault" : workspace,
      icon: workspace === "public" ? "public" : "folder_managed",
      items,
    }))
  } catch {
    return []
  }
}

async function fetchBookmarks() {
  const knowledgeStacks = await fetchKnowledgeStacks()

  try {
    const res = await fetch(`${API_BASE}/api/knowledge?type=bookmark`, {
      signal: AbortSignal.timeout(5000),
    })
    if (res.ok) {
      const data = await res.json()
      const raw = data.items || data || []
      const items: StackItem[] = raw.map((bookmark: any) => ({
        id: bookmark.id || bookmark.url,
        title: bookmark.title || bookmark.name || "Untitled",
        url: bookmark.url || bookmark.link || "",
        description: bookmark.description || bookmark.summary || "",
        tags: (bookmark.tags || bookmark.keywords || []).map((tag: string) => normalizeTag(tag)).filter(Boolean),
        groups: [],
      }))
      if (items.length) {
        stacks.value = [{ id: "bookmarks", title: "Bookmarks", icon: "bookmark", items }, ...knowledgeStacks]
        applySessionMeta()
        pruneSelectedTags()
        return
      }
    }
  } catch {
    // backend offline
  }

  stacks.value = knowledgeStacks
  applySessionMeta()
  pruneSelectedTags()
}

async function runResearchSearch() {
  const query = searchQuery.value.trim()
  if (!query || researchSearching.value) return
  researchSearching.value = true
  researchNotice.value = "Searching local collections and synthesizing grounded research…"
  groundedResult.value = null
  try {
    const localResponse = await ucoreApi.knowledge.search(query)
    const localRaw = (((localResponse.data as any)?.results || (localResponse.data as any)?.items || []) as any[])
    const localItems: StackItem[] = localRaw.map((item) => ({
      id: item.id || item.path || `local-${item.title}`,
      title: item.title || item.filename || item.path || "Knowledge note",
      description: item.snippet || item.description || item.path || "Local knowledge result",
      tags: ["#knowledge", normalizeTag(item.vault_layer || item.source || "vault")].filter(Boolean),
      groups: [item.vault_layer || item.source || "User Vault"],
    }))

    let webItems: StackItem[] = []
    try {
      const grounded = await searchGrounded(query)
      if (grounded && grounded.summary) {
        groundedResult.value = grounded
        webItems = (grounded.citations || []).map((cite) => ({
          id: `grounded-${Date.now()}-${cite.index}`,
          title: cite.title,
          url: cite.uri,
          description: cite.snippet || grounded.summary.slice(0, 120),
          tags: ["#grounded", "#web", normalizeTag(query)],
          groups: ["Grounded Sources"],
        }))
      }
    } catch {
      // Fall back to standard searchResearch
      try {
        webItems = (await searchResearch(query)).map((item, index) => ({
          id: `web-${Date.now()}-${index}`,
          title: item.title,
          url: item.url,
          description: item.description,
          tags: ["#web", normalizeTag(query)],
          groups: ["Online sources"],
        }))
      } catch {
        researchNotice.value = localItems.length ? "Showing offline matches; online search is unavailable." : "Online search is unavailable."
      }
    }

    const retained = stacks.value.filter((stack) => !["search-local", "search-web"].includes(stack.id))
    stacks.value = [
      ...(localItems.length ? [{ id: "search-local", title: "Vault & Knowledge", icon: "folder_managed", items: localItems }] : []),
      ...(webItems.length ? [{ id: "search-web", title: "Grounded & Online Sources", icon: "public", items: webItems }] : []),
      ...retained,
    ]
    researchNotice.value = `${localItems.length} offline · ${webItems.length} online results`
  } finally {
    researchSearching.value = false
  }
}

async function saveGroundedToBinder() {
  if (!groundedResult.value) return
  const query = groundedResult.value.query || "Research Dossier"
  const safeTitle = query.replace(/[^a-zA-Z0-9 -]+/g, "").trim() || "Research Dossier"
  const citationsMd = (groundedResult.value.citations || [])
    .map((c) => `- [${c.title}](${c.uri}): ${c.snippet}`)
    .join("\n")
  const content = [
    "---",
    `title: "${safeTitle} Research Dossier"`,
    "type: notebook",
    "runtime: gemini",
    `created: "${new Date().toISOString()}"`,
    `tags: [research, grounded, ${normalizeTag(query)}]`,
    "---",
    "",
    `# ${safeTitle} — Grounded Research Dossier`,
    "",
    "## Executive Synthesis",
    groundedResult.value.summary,
    "",
    "## Sources & Citations",
    citationsMd,
    "",
  ].join("\n")

  try {
    const res = await ucoreApi.userWorkflow.importMarkdown({
      content,
      source_format: "markdown",
      title: `${safeTitle} Research Dossier`,
      binder: researchBinder.value,
      require_existing_binder: Boolean(props.binderId),
      vault_layer: "user",
      filename: `${safeTitle.toLowerCase().replace(/\s+/g, "-")}.notebook.md`,
      metadata: {
        imported_from: "browserui.grounded-search",
        type: "notebook",
      },
    })
    if (!res.ok) throw new Error("Could not save dossier to the local vault.")
    researchNotice.value = `Dossier saved to the selected Binder in User Vault.`
  } catch (err: any) {
    researchNotice.value = `Failed to save dossier: ${err?.message || err}`
  }
}

async function intakeFromSafari() {
  safariIntaking.value = true
  try {
    const res = await getActiveSafariTab()
    if (res.ok && res.url) {
      searchQuery.value = res.url
      researchNotice.value = `Intake from Safari: "${res.title || res.url}"`
      await runResearchSearch()
    } else {
      researchNotice.value = res.error || "Could not retrieve active Safari tab. Is Safari open?"
    }
  } catch (err: any) {
    researchNotice.value = `Safari intake error: ${err?.message || err}`
  } finally {
    safariIntaking.value = false
  }
}

async function exportSynthesisToNotes() {
  if (!groundedResult.value) return
  exportingNotes.value = true
  const query = groundedResult.value.query || "Research Dossier"
  const title = `${query} — uDOS Grounded Synthesis`
  const citationsMd = (groundedResult.value.citations || [])
    .map((c) => `- [${c.title}](${c.uri}): ${c.snippet}`)
    .join("\n")
  const md = `# ${title}\n\n## Synthesis\n${groundedResult.value.summary}\n\n## Verified Sources\n${citationsMd}`
  try {
    const res = await exportToAppleNotes(title, md)
    if (res.ok) {
      researchNotice.value = `Exported dossier to Apple Notes.`
    } else {
      researchNotice.value = res.error || "Failed to export to Apple Notes."
    }
  } catch (err: any) {
    researchNotice.value = `Notes export error: ${err?.message || err}`
  } finally {
    exportingNotes.value = false
  }
}



async function handleResearchCard(card: DisplayCard | StackItem) {
  try {
    const tags = card.tags?.length ? card.tags : ["#research"]
    // Mission-tagged, binder-less: pass "" so the backend resolves the
    // mission Binder at save time instead of forcing literal "research".
    const response = await startResearch(card.url ?? "", props.binderId || (props.missionId ? "" : "research"), tags, "full", props.missionId)
    researchJobs.value.unshift({
      id: response.job_id || "0",
      url: card.url ?? "",
      binder: researchBinder.value,
      state: "pending",
      progress: 0,
    })
    researchNotice.value = "Research queued";
  } catch (error) {
    researchNotice.value = error instanceof Error ? error.message : "Could not start research.";
  }
}

async function enhanceCard(card: DisplayCard | StackItem) {
  try {
    const scraped = await fetchScrape(card.url ?? "")
    if (!scraped) return
    const nextText = scraped.text || scraped.description || card.description
    researchContent.value = { ...researchContent.value, [card.id]: nextText }
    if (selectedCard.value?.id === card.id) {
      editorContent.value = nextText
      editorMeta.value = {
        source: card.url,
        score: card.score,
        tags: card.tags,
        title: scraped.title || card.title,
      }
    }
  } catch {
    // backend offline
  }
}

async function batchResearch() {
  const selected = new Set(batchSelected.value)
  const cards = flattenCards().filter((card) => selected.has(card.id))
  for (const card of cards) {
    await handleResearchCard(card)
  }
  batchSelected.value = []
}

async function compileSelectionToBinder() {
  const selected = new Set(batchSelected.value)
  const cards = flattenCards().filter((card) => selected.has(card.id))
  if (!cards.length) return
  const topic = selectedTags.value[0]?.replace(/^#/, "") || "Research collection"
  const content = cards
    .map((card) => `## ${card.title}\n\n${researchContent.value[card.id] || card.description}\n\n${card.url ? `Source: ${card.url}` : ""}`)
    .join("\n\n---\n\n")
  const tags = [...new Set(cards.flatMap((card) => card.tags))]
  await saveToBinder({ title: topic, content, tags })
  batchSelected.value = []
}

function sendToChatUI() {
  chat.sendMessage(
    `Research this topic and provide a structured plan:\n\nTitle: ${editorMeta.value.title || ""}\nSource: ${editorMeta.value.source || ""}\n\nContent:\n${editorContent.value.slice(0, 2000)}`,
  )
}

async function saveToBinder(payload: { title: string; content: string; tags: string[] }) {
  const filename = `${payload.title || "research-note"}.md`.toLowerCase().replace(/\s+/g, "-")
  const content = payload.content

  const imported = await ucoreApi.userWorkflow.importMarkdown({
    content,
    source_format: "markdown",
    title: payload.title || "Research note",
    filename,
    binder: researchBinder.value,
    require_existing_binder: Boolean(props.binderId),
    vault_layer: "user",
    metadata: {
      source: editorMeta.value.source || "browserui",
      tags: payload.tags,
      captured_by: "browserui",
    },
  })
  if (!imported.ok || !(imported.data as any)?.path) {
    window.alert("Could not save this research note to the local vault.")
    return
  }
  const persistedPath = String((imported.data as any).workspace_path || (imported.data as any).path)
  await wf.openVaultDocument(persistedPath, filename, researchBinder.value)

  router.push({ path: "/workflow", query: { tab: "editor" } })
}

// Research jobs polling using shared usePolling composable
const { state: researchPollingState, pause: pauseResearchPolling, resume: resumeResearchPolling } = usePolling(
  hydrateResearchJobs,
  {
    activeInterval: 5000,
    idleInterval: 30000,
    pauseWhenHidden: true,
    pauseWhenOffline: true,
    immediate: true,
  },
);

let researchViewActive = true;

// Keep old timer for backward compatibility during transition
let researchRefreshTimer: ReturnType<typeof setTimeout> | undefined;
let researchRefreshInFlight = false;

async function refreshResearchProgress() {
  if (researchRefreshTimer) clearTimeout(researchRefreshTimer);
  if (researchRefreshInFlight || !researchViewActive) return;
  researchRefreshInFlight = true;
  try {
    if (!document.hidden && navigator.onLine !== false) await hydrateResearchJobs();
  } finally {
    researchRefreshInFlight = false;
    if (researchViewActive) {
      const active = researchJobs.value.some(job => !["completed", "failed", "cancelled"].includes(job.state));
      researchRefreshTimer = setTimeout(refreshResearchProgress, active ? 5000 : 30000);
    }
  }
}

onBeforeUnmount(() => {
  researchViewActive = false;
  if (researchRefreshTimer) clearTimeout(researchRefreshTimer);
  document.removeEventListener("visibilitychange", refreshResearchProgress);
  window.removeEventListener("online", refreshResearchProgress);
});

async function hydrateResearchJobs() {
  try {
    const jobs = await listResearchJobs(undefined, props.binderId, props.missionId)
    researchJobs.value = jobs.map(job => ({ ...job, result: typeof job.result === "string" ? JSON.parse(job.result || "null") : job.result }))
  } catch {
    // backend offline
  }
}

async function detectKnowledgeGaps() {
  try {
    researchGaps.value = await listResearchGaps()
  } catch {
    // backend offline
  }
}

async function retryResearchJob(job: { id: string }) {
  try {
    const response = await fetch(`${API_BASE}/api/research/${encodeURIComponent(job.id)}/retry`, { method: "POST", signal: AbortSignal.timeout(8000) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Could not retry research.");
    await hydrateResearchJobs();
    researchNotice.value = "Research queued";
  } catch (error) {
    researchNotice.value = error instanceof Error ? error.message : "Could not retry research.";
  }
}

async function cancelResearchJob(job: { id: string }) {
  try {
    const response = await fetch(`${API_BASE}/api/research/${encodeURIComponent(job.id)}/cancel`, { method: "POST", signal: AbortSignal.timeout(8000) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Could not cancel research.");
    await hydrateResearchJobs();
  } catch (error) {
    researchNotice.value = error instanceof Error ? error.message : "Could not cancel research.";
  }
}

async function approveJob(job: any) {
  try {
    const result = typeof job.result === "string" ? JSON.parse(job.result) : job.result;
    if (!result?.file) throw new Error("This job has no saved note.");
    // Research outputs are saved beneath Vault; the editor API accepts the
    // relative workspace path and performs its own boundary validation.
    const marker = "/Vault/";
    const index = result.file.indexOf(marker);
    if (index < 0) throw new Error("Saved note is outside the workspace.");
    const path = "/" + result.file.slice(index + marker.length);
    await workspace.selectFile({ id: path, path, name: path.split("/").pop() || "Research.md", type: "file", extension: "md" });
    if (workspace.error) throw new Error(workspace.error);
    await router.push({ path: "/workflow", query: { tab: "editor" } });
  } catch (error) {
    researchNotice.value = error instanceof Error ? error.message : "Could not open note.";
  }
}

async function startResearchJob(payload: { url: string; binder?: string; tags?: string[]; mode?: string }) {
  try {
    // binderId wins; an explicit payload binder is honoured only with no
    // mission. A mission-tagged, binder-less start leaves the binder empty
    // so the backend resolves the mission's result Binder at save time.
    const binder = props.binderId || (props.missionId ? "" : payload.binder || "research");
    await startResearch(payload.url, binder, payload.tags || [], payload.mode || "full", props.missionId);
    await hydrateResearchJobs();
    researchNotice.value = "Research queued";
  } catch (error) {
    researchNotice.value = error instanceof Error ? error.message : "Could not start research.";
  }
}

function fillResearchGap(gap: any) {
  const query = gap?.query || gap?.topic || gap?.title || ""
  if (props.queueOnly) {
    void router.push({
      path: "/workflow",
      query: { tab: "research", ...(props.binderId ? { binder: props.binderId } : {}), q: String(query) },
    })
    return
  }
  activeTab.value = "cards"
  searchQuery.value = String(query)
  void runResearchSearch()
}

function saveSession() {
  const cardMeta: Record<string, { tags: string[]; groups: string[] }> = {}
  for (const stack of stacks.value) {
    for (const item of stack.items) {
      cardMeta[item.id] = {
        tags: item.tags,
        groups: item.groups || [],
      }
    }
  }

  localStorage.setItem(
    sessionKey.value,
    JSON.stringify({
      searchQuery: searchQuery.value,
      selectedTags: selectedTags.value,
      sortKey: sortKey.value,
      groupBy: groupBy.value,
      density: density.value,
      customTopics: customTopics.value,
      customGroups: customGroups.value,
      cardMeta,
    }),
  )
}

function loadSession() {
  try {
    const raw = localStorage.getItem(sessionKey.value)
    if (!raw) return
    const data = JSON.parse(raw)

    searchQuery.value = data.searchQuery || ""
    selectedTags.value = data.selectedTags || []
    sortKey.value = data.sortKey || "relevance"
    groupBy.value = data.groupBy || "stack"
    density.value = data.density || "stacked"
    customTopics.value = data.customTopics || []
    customGroups.value = data.customGroups || []
    sessionCardMeta.value = data.cardMeta || {}
  } catch {
    // ignore malformed session data
  }
}

watch(
  [searchQuery, selectedTags, sortKey, groupBy, density, customTopics, customGroups, researchJobs, stacks],
  () => saveSession(),
  { deep: true },
)

async function refreshQueue() {
  await Promise.all([hydrateResearchJobs(), detectKnowledgeGaps()])
}

defineExpose({ refreshQueue })

watch(activeTab, (tab) => {
  if (tab === "dashboard") void hydrateResearchJobs()
})

onMounted(async () => {
  loadSession()
  if (props.embedded && !props.queueOnly && typeof route.query.q === "string") {
    searchQuery.value = route.query.q
    void runResearchSearch()
  }
  await fetchBookmarks()
  await Promise.all([hydrateResearchJobs(), detectKnowledgeGaps()])
})
</script>

<style scoped>
.browserui--queue,
.browserui--queue > .browserui-shell { display: contents; }

.browserui-shell {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  padding: 0;
  overflow: hidden;

  --browserui-toolbar-text-size: var(--usx-font-size-sm);
  --browserui-toolbar-label-size: var(--usx-font-size-xs);
  --browserui-toolbar-prefix-size: var(--browserui-toolbar-text-size);
  --browserui-toolbar-control-height: var(--usx-control-size-sm);
  --browserui-toolbar-prefix-width: calc(var(--usx-touch-min) * 1.45);
  --browserui-toolbar-combo-width: calc(var(--usx-touch-min) * 3.15);
  --browserui-toolbar-pill-height: calc(var(--usx-control-size-sm) - var(--usx-spacing-xs));
  --browserui-toolbar-row-gap: var(--usx-spacing-sm);
  --browserui-toolbar-inline-gap: var(--usx-spacing-sm);
  --browserui-toolbar-panel-padding: var(--usx-spacing-sm);
  --browserui-toolbar-search-max-width: calc(var(--usx-touch-min) * 7);
}

.browserui-body {
  display: flex;
  position: relative;
  flex: 1;
  min-height: 0;
  overflow: hidden;
}

.browserui-zen {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  width: min(760px, 100%);
  margin: clamp(48px, 10vh, 112px) auto var(--usx-spacing-xl);
  text-align: center;
}

.browserui-zen__research {
  align-self: flex-end;
  display: inline-flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  border: 0;
  background: transparent;
  color: var(--usx-color-on-surface-muted);
  cursor: pointer;
}

.browserui-zen__mark {
  display: grid;
  place-items: center;
  width: 64px;
  height: 64px;
  border-radius: 50%;
  background: color-mix(in srgb, var(--usx-color-primary) 12%, transparent);
  color: var(--usx-color-primary);
  font-size: 32px;
}

.browserui-zen h1 {
  margin: var(--usx-spacing-md) 0 var(--usx-spacing-xs);
  font-size: clamp(1.75rem, 5vw, 2.75rem);
}

.browserui-zen > p {
  margin: 0 0 var(--usx-spacing-lg);
  color: var(--usx-color-on-surface-muted);
}

.browserui-zen__search {
  position: relative;
  width: 100%;
}

.browserui-zen__search :deep(.u-input) {
  min-height: 64px;
  height: 64px;
  padding-left: var(--usx-spacing-lg);
  padding-right: 52px;
  border-radius: var(--usx-radius-full);
  background: var(--usx-color-surface);
  box-shadow: none;
}

.browserui-zen__search :deep(.u-input__field) {
  min-height: 0;
  height: 100%;
  padding: 0;
  border: 0;
  border-radius: 0;
  background: transparent;
  box-shadow: none;
  font-size: var(--usx-font-size-lg);
}

.browserui-zen__safari-btn {
  position: absolute;
  top: 50%;
  right: calc(var(--usx-control-size-md) + var(--usx-spacing-sm));
  transform: translateY(-50%);
  display: inline-flex;
  align-items: center;
  gap: 4px;
  border: 1px solid var(--usx-color-border);
  background: var(--usx-color-surface-variant);
  color: var(--usx-color-on-surface);
  border-radius: var(--usx-radius-full);
  padding: 3px 10px;
  font-size: var(--usx-font-size-xs);
  cursor: pointer;
  transition: all 0.15s ease;
}

.browserui-zen__safari-btn:hover:not(:disabled) {
  background: var(--usx-color-surface);
  border-color: var(--usx-color-primary);
  color: var(--usx-color-primary);
}

.browserui-zen__safari-btn:disabled {
  opacity: 0.6;
}

.browserui-zen__clear {
  position: absolute;
  top: 50%;
  right: calc(var(--usx-control-size-md) + 115px);
  transform: translateY(-50%);
  border: 0;
  background: transparent;
  color: var(--usx-color-on-surface-muted);
}

.browserui-zen__submit {
  position: absolute;
  top: 50%;
  right: var(--usx-spacing-xs);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--usx-control-size-md);
  height: var(--usx-control-size-md);
  min-height: 0;
  padding: 0;
  transform: translateY(-50%);
  border: 0;
  border-radius: var(--usx-radius-full);
  background: var(--usx-color-primary);
  color: var(--usx-color-on-primary);
}
.browserui-zen__submit:disabled { opacity: .45; }
.browserui-zen__notice { margin: var(--usx-spacing-xs) 0 0 !important; color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-xs); }

/* ─── Grounded Research Box ──────────────────────────────────────── */
.browserui-grounded-box {
  width: min(840px, 100%);
  margin: var(--usx-spacing-md) auto 0;
  padding: var(--usx-spacing-md);
  background: var(--usx-color-surface);
  border: 1px solid var(--usx-color-primary);
  border-radius: var(--usx-radius-md);
  text-align: left;
  box-shadow: 0 4px 16px color-mix(in srgb, var(--usx-color-info) 8%, transparent);
}

.browserui-grounded-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--usx-spacing-xs);
  margin-bottom: var(--usx-spacing-xs);
}

.browserui-grounded-title {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  color: var(--usx-color-primary);
  font-size: var(--usx-font-size-sm);
}

.browserui-grounded-actions {
  display: inline-flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
}

.browserui-grounded-live {
  font-size: 10px;
  padding: 1px var(--usx-spacing-xs);
  background: color-mix(in srgb, var(--usx-color-info) 15%, transparent);
  border-radius: var(--usx-radius-full);
  text-transform: uppercase;
  font-weight: var(--usx-font-weight-bold);
  letter-spacing: 0.05em;
}

.browserui-grounded-summary {
  font-size: var(--usx-font-size-sm);
  line-height: 1.5;
  color: var(--usx-color-on-surface);
  margin: var(--usx-spacing-xs) 0 !important;
}

.browserui-grounded-citations {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--usx-spacing-xs);
  margin-top: var(--usx-spacing-xs);
  padding-top: var(--usx-spacing-xs);
  border-top: var(--usx-border-width) solid var(--usx-color-border);
}

.browserui-grounded-citations-label {
  font-size: var(--usx-font-size-xs);
  color: var(--usx-color-on-surface-muted);
}

.browserui-citation-pill {
  font-size: var(--usx-font-size-xs);
  color: var(--usx-color-primary);
  text-decoration: none;
  background: var(--usx-color-surface-variant);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-full);
  padding: 1px var(--usx-spacing-xs);
  max-width: 220px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.browserui-citation-pill:hover {
  text-decoration: underline;
  border-color: var(--usx-color-primary);
}

.browserui-zen .browserui-pillrail {
  justify-content: center;
  margin-top: var(--usx-spacing-md);
}

.browserui-zen__selection {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-wrap: wrap;
  gap: var(--usx-spacing-sm);
  margin-top: var(--usx-spacing-md);
}


.browserui-results {
  display: flex;
  flex-direction: column;
  width: min(760px, 100%);
  margin: 0 auto;
  gap: var(--usx-spacing-md);
}

@media (max-width: 640px) {
  .browserui-zen {
    margin-top: var(--usx-spacing-xl);
  }
}

.browserui-canvas {
  flex: 1;
  min-width: 0;
  overflow-y: auto;
  padding: var(--usx-spacing-sm) var(--usx-spacing-md) var(--usx-spacing-md);
}

.browserui-toolbar {
  display: grid;
  gap: var(--usx-spacing-md);
  position: relative;
  background: transparent;
  border: none;
  border-radius: 0;
  padding: 0;
  margin-bottom: var(--usx-spacing-sm);
}

.browserui-toolbar__row {
  display: grid;
  align-items: stretch;
  gap: var(--usx-spacing-sm);
  min-width: 0;
}

.browserui-toolbar__row--primary {
  grid-template-columns: minmax(0, auto) minmax(0, 1fr);
}

.browserui-toolbar__row--secondary {
  grid-template-columns: minmax(0, 1fr) auto auto;
}

.browserui-toolbar__row--secondary {
  margin-top: 0;
}

.browserui-panel {
  background: linear-gradient(
    180deg,
    color-mix(in srgb, var(--usx-color-primary) 3%, transparent) 0%,
    transparent 20%
  );
}

.browserui-panel__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--usx-spacing-md);
  flex-wrap: wrap;
}

.browserui-panel__badges {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
}

.browserui-actions-row {
  display: flex;
  gap: var(--usx-spacing-sm);
  flex-wrap: wrap;
  margin-top: var(--usx-spacing-sm);
}

.browserui-stats {
  --browserui-stat-column-min: calc(var(--usx-touch-min) * 3.75);
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, var(--browserui-stat-column-min)), 1fr));
  gap: var(--usx-spacing-md);
  min-width: 0;
}

.browserui-stat {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--usx-spacing-xs);
  padding: var(--usx-spacing-lg);
  background: var(--usx-color-surface);
  border-radius: var(--usx-radius-lg);
  min-width: 12ch;
  border: var(--usx-border-width) solid var(--usx-color-border);
}

.browserui-stat__value {
  font-size: var(--usx-font-size-2xl);
  font-weight: var(--usx-font-weight-bold);
  line-height: var(--usx-line-height-tight);
  color: var(--usx-color-on-surface);
}

.browserui-stat__label {
  font-size: var(--usx-font-size-base);
  color: var(--usx-color-on-surface-muted);
}

.browserui-stat__value--success {
  color: var(--usx-color-success);
}

.browserui-stat__value--info {
  color: var(--usx-color-primary);
}

.browserui-stat__value--warning {
  color: var(--usx-color-warning);
}

.browserui-section {
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-sm);
  padding: var(--usx-spacing-md);
  background: var(--usx-color-surface);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-lg);
  box-shadow: 0 var(--usx-border-width-thick) 0
    color-mix(in srgb, var(--usx-color-border) 35%, transparent);
}

.browserui-section__title {
  margin: 0;
  font-size: var(--usx-font-size-sm);
  font-weight: var(--usx-font-weight-semibold);
  color: var(--usx-color-on-surface-muted);
  text-transform: none;
  letter-spacing: normal;
  padding-bottom: var(--usx-spacing-xs);
  border-bottom: var(--usx-border-width) solid color-mix(in srgb, var(--usx-color-border) 70%, transparent);
}

.browserui-search {
  width: min(100%, var(--browserui-toolbar-search-max-width));
  min-width: 0;
}

.browserui-toolbar__controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--browserui-toolbar-inline-gap);
  justify-content: flex-start;
  min-width: 0;
}

.browserui-field {
  display: grid;
  grid-auto-flow: column;
  align-items: center;
  gap: var(--browserui-toolbar-inline-gap);
  color: var(--usx-color-on-surface-muted);
  font-size: var(--browserui-toolbar-text-size);
  font-family: var(--usx-font-family-sans);
  font-weight: var(--usx-font-weight-medium);
  white-space: nowrap;
}

.browserui-field__label {
  font-size: var(--browserui-toolbar-label-size);
  color: var(--usx-color-on-surface-muted);
  line-height: var(--usx-line-height-tight);
}

.browserui-combo {
  display: inline-flex;
  align-items: stretch;
  flex: 0 0 var(--browserui-toolbar-combo-width);
  width: var(--browserui-toolbar-combo-width);
  height: var(--browserui-toolbar-control-height);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-sm);
  background: color-mix(in srgb, var(--usx-color-surface) 92%, var(--usx-color-surface-variant));
  overflow: hidden;
}

.browserui-combo__prefix {
  display: inline-flex;
  align-items: center;
  justify-content: flex-start;
  flex: 0 0 var(--browserui-toolbar-prefix-width);
  min-width: var(--browserui-toolbar-prefix-width);
  max-width: var(--browserui-toolbar-prefix-width);
  width: var(--browserui-toolbar-prefix-width);
  height: 100%;
  padding: 0 var(--usx-spacing-sm);
  font-size: var(--browserui-toolbar-prefix-size);
  font-family: var(--usx-font-family-sans);
  font-weight: var(--usx-font-weight-medium);
  line-height: var(--usx-line-height-tight);
  color: var(--usx-color-on-surface-muted);
  background: color-mix(in srgb, var(--usx-color-surface-variant) 72%, var(--usx-color-surface));
  border-right: var(--usx-border-width) solid var(--usx-color-border);
  white-space: nowrap;
}

.browserui-select {
  appearance: none;
  -webkit-appearance: none;
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-sm);
  background:
    linear-gradient(45deg, transparent 50%, var(--usx-color-on-surface-muted) 50%) calc(100% - var(--usx-spacing-sm)) calc(50% - 1px) / 6px 6px no-repeat,
    linear-gradient(135deg, var(--usx-color-on-surface-muted) 50%, transparent 50%) calc(100% - var(--usx-spacing-xs)) calc(50% - 1px) / 6px 6px no-repeat,
    color-mix(in srgb, var(--usx-color-surface) 92%, var(--usx-color-surface-variant));
  color: var(--usx-color-on-surface);
  min-height: var(--browserui-toolbar-control-height);
  min-width: calc(var(--usx-touch-min) * 1.6);
  padding: 0 var(--usx-spacing-xl) 0 var(--usx-spacing-sm);
  font-size: var(--browserui-toolbar-text-size);
  font-family: var(--usx-font-family-sans);
  font-weight: var(--usx-font-weight-medium);
  line-height: var(--usx-line-height-tight);
  box-shadow: inset 0 1px 0 color-mix(in srgb, var(--usx-color-surface) 85%, transparent);
}

.browserui-select--combo {
  flex: 1 1 auto;
  height: 100%;
  min-height: 0;
  min-width: 0;
  border: none;
  border-radius: 0;
  font-size: var(--browserui-toolbar-prefix-size);
  line-height: var(--usx-line-height-tight);
  background:
    linear-gradient(45deg, transparent 50%, var(--usx-color-on-surface-muted) 50%) calc(100% - var(--usx-spacing-sm)) calc(50% - 1px) / 6px 6px no-repeat,
    linear-gradient(135deg, var(--usx-color-on-surface-muted) 50%, transparent 50%) calc(100% - var(--usx-spacing-xs)) calc(50% - 1px) / 6px 6px no-repeat,
    transparent;
}

.browserui-toolbar :deep(.u-input__field) {
  min-height: var(--browserui-toolbar-control-height);
  font-size: var(--browserui-toolbar-text-size);
}

.browserui-select:focus {
  outline: none;
  border-color: color-mix(in srgb, var(--usx-color-primary) 56%, transparent);
  box-shadow: 0 0 0 1px color-mix(in srgb, var(--usx-color-primary) 22%, transparent);
}

.browserui-combo:focus-within {
  border-color: color-mix(in srgb, var(--usx-color-primary) 56%, transparent);
  box-shadow: 0 0 0 1px color-mix(in srgb, var(--usx-color-primary) 22%, transparent);
}

.browserui-pillrail {
  display: flex;
  align-items: center;
  gap: var(--browserui-toolbar-inline-gap);
  overflow-x: auto;
  overflow-y: hidden;
  padding: var(--usx-spacing-xs) 0;
  min-width: 0;
}

.browserui-resultsbar {
  display: flex;
  align-items: center;
  gap: var(--browserui-toolbar-inline-gap);
  justify-content: center;
  min-height: var(--usx-touch-min-sm);
}

.browserui-resultsbar__text {
  color: var(--usx-color-on-surface-muted);
  font-size: var(--browserui-toolbar-label-size);
  font-family: var(--usx-font-family-sans);
  white-space: nowrap;
}

.browserui-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: var(--usx-border-width) solid var(--usx-color-border);
  background: var(--usx-color-surface);
  color: var(--usx-color-on-surface-muted);
  border-radius: var(--usx-radius-full);
  min-height: var(--browserui-toolbar-pill-height);
  padding: 0 var(--usx-spacing-sm);
  font-size: var(--browserui-toolbar-text-size);
  line-height: var(--usx-line-height-tight);
  cursor: pointer;
  white-space: nowrap;
}

.browserui-pill--active {
  border-color: var(--usx-color-primary);
  color: var(--usx-color-primary);
  background: color-mix(in srgb, var(--usx-color-primary) 10%, transparent);
}

.browserui-batch-tools {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  align-items: center;
  gap: var(--browserui-toolbar-inline-gap);
  min-width: 0;
}

.browserui-quickadd {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: var(--browserui-toolbar-inline-gap);
  min-width: 0;
}

.browserui-mini-input-wrap {
  min-width: 0;
  width: 100%;
}

.browserui-mini-input-wrap :deep(.u-input__field) {
  width: 100%;
}

.browserui-empty {
  display: grid;
  justify-items: center;
  text-align: center;
  gap: var(--usx-spacing-xs);
  padding: var(--usx-spacing-xl);
  border: var(--usx-border-width) dashed var(--usx-color-border);
  border-radius: var(--usx-radius-md);
  background: color-mix(in srgb, var(--usx-color-surface) 96%, var(--usx-color-background));
}

.browserui-empty :deep(.material-symbols-outlined) {
  font-size: var(--usx-font-size-xl);
  color: var(--usx-color-on-surface-muted);
}

.browserui-empty h3 {
  margin: 0;
  font-size: var(--usx-font-size-base);
  color: var(--usx-color-on-surface);
}

.browserui-empty p {
  margin: 0;
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface-muted);
}

.browserui-column__header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  padding-block-end: var(--usx-spacing-xs);
  border-bottom: var(--usx-border-width) solid color-mix(in srgb, var(--usx-color-border) 75%, transparent);
}

.browserui-column__title {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-sm);
  min-width: 0;
}

.browserui-column__title :deep(.material-symbols-outlined) {
  font-size: var(--usx-font-size-lg);
  color: var(--usx-color-primary);
}

.browserui-column__title h3 {
  margin: 0;
  font-size: var(--usx-font-size-xl);
  font-weight: var(--usx-font-weight-semibold);
  color: var(--usx-color-on-surface);
  line-height: var(--usx-line-height-tight);
  letter-spacing: var(--usx-letter-spacing-tight);
  white-space: normal;
  overflow-wrap: anywhere;
}

.browserui-column__count {
  color: var(--usx-color-on-surface);
  font-size: var(--usx-font-size-xs);
  font-family: var(--usx-font-family-mono);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-full);
  min-width: var(--usx-touch-min-sm);
  min-height: var(--usx-touch-min-sm);
  padding: 0 var(--usx-spacing-xs);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: color-mix(in srgb, var(--usx-color-surface-variant) 65%, var(--usx-color-surface));
}

.browserui-column__cards {
  --research-card-gap: 0px;
  display: flex;
  flex-direction: row;
  flex-wrap: nowrap;
  align-items: stretch;
  gap: var(--research-card-gap);
  min-height: 0;
  overflow-x: auto;
  overflow-y: hidden;
  padding-bottom: var(--usx-spacing-xs);
  scroll-snap-type: x proximity;
}

.browserui-column__cards--stacked {
  --research-card-gap: var(--usx-spacing-md);
}

.browserui-column__cards--comfortable {
  --research-card-gap: var(--usx-spacing-lg);
}

.browserui-card {
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-md);
  background: var(--usx-color-surface);
  padding: var(--usx-spacing-md);
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-sm);
  cursor: pointer;
  flex: 0 0 min(100%, 24rem);
  width: min(100%, 24rem);
  min-height: calc(var(--usx-touch-min) * 2.4);
  transition: border-color var(--usx-transition-fast), transform var(--usx-transition-fast), box-shadow var(--usx-transition-fast);
  scroll-snap-align: start;
}

.browserui-card:hover {
  border-color: var(--usx-color-primary);
  transform: translateY(calc(var(--usx-spacing-xs) * -0.2));
  box-shadow: 0 var(--usx-border-width-thick) var(--usx-spacing-sm)
    color-mix(in srgb, var(--usx-color-primary) 18%, transparent);
}

.browserui-card--active {
  border-color: var(--usx-color-primary);
  background: color-mix(in srgb, var(--usx-color-primary) 8%, var(--usx-color-surface));
}

.browserui-card--selected {
  box-shadow: 0 0 0 var(--usx-border-width) color-mix(in srgb, var(--usx-color-primary) 45%, transparent);
}

.browserui-card__top {
  display: flex;
  align-items: flex-start;
  gap: var(--usx-spacing-xs);
}

.browserui-card__check {
  accent-color: var(--usx-color-primary);
}

.browserui-card__title {
  flex: 1;
  font-size: var(--usx-font-size-sm);
  font-weight: var(--usx-font-weight-semibold);
  color: var(--usx-color-on-surface);
  line-height: var(--usx-line-height-tight);
  overflow-wrap: anywhere;
}

.browserui-card__desc {
  margin: 0;
  color: var(--usx-color-on-surface-muted);
  font-size: var(--usx-font-size-sm);
  line-height: var(--usx-line-height-normal);
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.browserui-card__score {
  border-radius: var(--usx-radius-full);
  padding: 0 var(--usx-spacing-xs);
  font-size: var(--usx-font-size-xs);
  font-family: var(--usx-font-family-mono);
}

.browserui-score--high {
  background: color-mix(in srgb, var(--usx-color-success) 20%, transparent);
  color: var(--usx-color-success);
}

.browserui-score--mid {
  background: color-mix(in srgb, var(--usx-color-warning) 20%, transparent);
  color: var(--usx-color-warning);
}

.browserui-score--low {
  background: color-mix(in srgb, var(--usx-color-info) 20%, transparent);
  color: var(--usx-color-info);
}

.browserui-card__tags {
  display: flex;
  gap: var(--usx-spacing-xs) var(--usx-spacing-sm);
  flex-wrap: wrap;
  margin-top: var(--usx-spacing-xs);
}

.browserui-card__tag {
  border-radius: var(--usx-radius-full);
  padding: 0 var(--usx-spacing-xs);
  background: var(--usx-color-surface-variant);
  color: var(--usx-color-primary);
  font-size: var(--usx-font-size-xs);
  line-height: var(--usx-line-height-normal);
}

.browserui-card__tag--group {
  color: var(--usx-color-info);
}

.browserui-card__actions {
  display: flex;
  gap: var(--usx-spacing-xs);
  margin-top: auto;
  padding-top: var(--usx-spacing-xs);
}

@media (max-width: 1400px) {
  .browserui-toolbar__row--primary,
  .browserui-toolbar__row--secondary {
    grid-template-columns: 1fr;
  }

  .browserui-toolbar__controls,
  .browserui-batch-tools,
  .browserui-resultsbar {
    width: 100%;
  }
}

.usx-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: var(--usx-spacing-xs);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-md);
  min-height: var(--usx-control-size-sm);
  padding: 0 var(--usx-spacing-sm);
  cursor: pointer;
  background: var(--usx-color-surface-variant);
  font-size: var(--usx-font-size-xs);
  color: var(--usx-color-on-surface);
  white-space: nowrap;
  transition: all var(--usx-transition-base);
}

.usx-btn:hover {
  background: var(--usx-color-surface-hover);
  border-color: var(--usx-color-primary);
}

.usx-btn--primary {
  background: var(--usx-color-primary);
  color: var(--usx-color-on-primary);
  border-color: var(--usx-color-primary);
}

.usx-btn--primary:hover {
  background: var(--usx-color-primary-hover);
}

.usx-btn--sm {
  min-height: 28px;
  padding: 0 var(--usx-spacing-xs);
}

.usx-btn--icon {
  width: var(--usx-control-size-sm);
  min-width: var(--usx-control-size-sm);
  padding: 0;
}

.browserui-editor {
  position: absolute;
  top: 0;
  right: 0;
  bottom: 0;
  width: min(50vw, 90ch);
  border-left: var(--usx-border-width) solid var(--usx-color-border);
  background: var(--usx-color-surface);
  display: flex;
  flex-direction: column;
  box-shadow: 0 0 var(--usx-spacing-lg) color-mix(in srgb, var(--usx-color-on-surface) 18%, transparent);
  z-index: 10;
  overflow-y: auto;
}

.browserui-editor-close {
  position: absolute;
  top: var(--usx-spacing-sm);
  right: var(--usx-spacing-sm);
  display: flex;
  align-items: center;
  justify-content: center;
  width: var(--usx-touch-min-sm);
  height: var(--usx-touch-min-sm);
  border: none;
  background: transparent;
  cursor: pointer;
  border-radius: var(--usx-radius-sm);
  color: var(--usx-color-on-surface-muted);
  z-index: 1;
}

.browserui-editor-close:hover {
  background: var(--usx-color-surface-variant);
  color: var(--usx-color-on-surface);
}

@media (max-width: 900px) {
  .browserui-body {
    flex-direction: column;
  }

  .browserui-toolbar__row {
    grid-template-columns: 1fr;
    align-items: start;
  }

  .browserui-resultsbar {
    justify-self: start;
    width: 100%;
    justify-content: flex-start;
  }

  .browserui-toolbar__controls,
  .browserui-batch-tools {
    grid-auto-flow: row;
    grid-auto-columns: 1fr;
    justify-content: stretch;
    width: 100%;
  }

  .browserui-field {
    grid-template-columns: auto 1fr;
  }

  .browserui-combo {
    width: 100%;
  }

  .browserui-select--combo {
    min-width: 0;
    width: 100%;
  }

  .browserui-select,
  .browserui-mini-input-wrap {
    width: 100%;
    max-width: none;
  }

  .browserui-batch-tools {
    grid-template-columns: 1fr;
  }

  .browserui-column__cards {
    scroll-snap-type: none;
  }

  .browserui-card {
    flex-basis: min(100%, 20rem);
    width: min(100%, 20rem);
  }

  .browserui-editor {
    position: fixed;
    top: auto;
    left: 0;
    right: 0;
    bottom: 0;
    width: auto;
    max-height: 70vh;
    border-left: none;
    border-top: var(--usx-border-width) solid var(--usx-color-border);
  }
}

.browserui--workflow > .browserui-shell {
  flex: 1;
  min-width: 0;
  height: auto;
  padding: 0;
}

.browserui--workflow .browserui-canvas {
  padding: var(--wf-zen-pad, var(--usx-spacing-md));
}

.browserui--workflow .browserui-zen,
.browserui--workflow .browserui-results {
  width: 100%;
  margin-inline: 0;
}

.browserui--workflow .browserui-zen {
  margin-block-start: 0;
  align-items: center;
  text-align: center;
}

.browserui--workflow .browserui-results {
  max-width: calc(48rem + var(--usx-spacing-lg));
}

.browserui--workflow .browserui-card {
  box-sizing: border-box;
  flex-basis: calc((100% - var(--research-card-gap)) / 2);
  min-width: 0;
}

@media (max-width: 40rem) {
  .browserui--workflow .browserui-card {
    flex-basis: 100%;
  }
}

/* Shared compact control geometry, without nested input/button borders. */
.browserui-zen { margin-block: 24px; align-items: flex-start; text-align: left; }
.browserui-zen__mark { width: 40px; height: 40px; font-size: 24px; }
.browserui-zen h1 { font-size: var(--usx-font-size-xl); line-height: 1.3; }
.browserui-zen__search { display: flex; align-items: center; gap: 4px; box-sizing: border-box; min-height: 44px; padding: 4px 6px; border: 1px solid var(--usx-color-border); border-radius: var(--usx-radius-md); background: var(--usx-color-surface); }
.browserui-zen__search :deep(.u-input) { flex: 1 1 auto; min-width: 0; height: 34px; min-height: 34px; padding: 0 4px; border: 0; border-radius: 0; background: transparent; margin: 0; }
.browserui-zen__search :deep(.u-input__field) { font-size: var(--usx-font-size-base); margin: 0; }
.browserui-zen__search:focus-within { outline: 2px solid var(--usx-color-primary); outline-offset: 1px; }
.browserui-zen__search button.usx-btn { position: static; transform: none; display: inline-flex; align-items: center; justify-content: center; flex: 0 0 auto; gap: 4px; height: 32px; min-height: 32px; margin: 0; padding: 0 8px; border: 0; border-radius: var(--usx-radius-sm); box-shadow: none; font-size: var(--usx-font-size-sm); line-height: 1; }
.browserui-zen__search button :deep(.u-icon) { width: 20px; height: 20px; font-size: 20px; }
.browserui-zen__clear, .browserui-zen__submit { width: 32px; }
.browserui-pill { display: inline-flex; align-items: center; min-height: 28px; margin: 0; padding: 2px 8px; font-size: var(--usx-font-size-sm); line-height: 1.2; box-shadow: none; }
.browserui-card { text-align: left; }
.browserui-actions-row .usx-btn, .browserui-batch-tools .usx-btn, .browserui-card__actions .usx-btn { display: inline-flex; align-items: center; justify-content: center; gap: 4px; min-height: 32px; margin: 0; padding: 4px 8px; font-size: var(--usx-font-size-sm); }
@media (max-width: 40rem) { .browserui-zen__safari-btn span { display: none; } }
</style>
