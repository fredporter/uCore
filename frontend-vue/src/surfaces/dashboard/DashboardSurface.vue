<template>
  <div
    class="surface"
    :class="{
      'surface--tab-nav-vertical': shell.tabOrientation === 'vertical',
    }"
  >
    <aside v-if="connectionSetupNeeded" class="dashboard-setup"><span>Set up your local profile and workspace.</span><button class="usx-btn" @click="router.push('/setup')">Set up workspace</button></aside>
    <SurfaceTabNav
      v-model="activeHubTab"
      :tabs="visibleHubTabs"
      :orientation="shell.tabOrientation"
      @toggle-orientation="shell.toggleTabOrientation()"
    />
    <div class="surface__content">
      <div class="dashboard-surface">
        <h1 v-if="activeHubTab === 'dashboard'" class="dashboard-surface__title">Dashboard</h1>
        <SocialDashboardPanel v-if="activeHubTab === 'social'" />

        <div v-if="activeHubTab === 'dashboard'" class="dashboard-surface__widgets">

          <section v-if="wf.missions.length" class="dashboard-surface__section" aria-labelledby="dashboard-mission-heading">
            <div class="dashboard-surface__section-header">
              <h2 id="dashboard-mission-heading" class="dashboard-surface__section-title">
                <button type="button" class="usx-btn dashboard-surface__disclosure"
                  :aria-expanded="!collapsed.mission" aria-controls="dashboard-mission-content"
                  @click="collapsed.mission = !collapsed.mission">
                  <UIcon :name="collapsed.mission ? 'chevron_right' : 'expand_more'" aria-hidden="true" />
                  Mission
                </button>
              </h2>
              <RouterLink class="usx-btn dashboard-surface__header-action" to="/workflow?tab=mission-control"
                aria-label="Open Mission Control" title="Open Mission Control">
                <UIcon name="open_in_new" aria-hidden="true" />
              </RouterLink>
            </div>
            <div v-show="!collapsed.mission" id="dashboard-mission-content" class="dashboard-surface__widget-content">
              <div v-if="activeMission" class="dashboard-surface__mission">
                <h3>{{ activeMission.title }}</h3>
                <p class="dashboard-surface__mission-meta">
                  <span class="mission-status-badge" :class="`mission-status-badge--${activeMission.status}`">{{ activeMission.status }}</span>
                  <span>{{ activeMissionProgress.completed }} of {{ activeMissionProgress.total }} tasks done</span>
                </p>
                <p v-if="activeMission.description" class="dashboard-surface__mission-desc">{{ activeMission.description }}</p>
                <div class="dashboard-surface__mission-actions">
                  <RouterLink class="usx-btn" :to="{ path: '/workflow', query: { tab: 'tasks', mission: activeMission.id } }"><UIcon name="checklist" />Tasks</RouterLink>
                  <RouterLink class="usx-btn" :to="{ path: '/workflow', query: { tab: 'queue', mission: activeMission.id } }"><UIcon name="queue" />Queue</RouterLink>
                  <RouterLink v-if="activeMission.binder" class="usx-btn" :to="{ path: '/workflow', query: { tab: 'binder', binder: activeMission.binder } }"><UIcon name="book" />Binder</RouterLink>

                </div>
                <div v-if="nextMissionTask" class="dashboard-surface__next-task">
                  <strong>Next:</strong>
                  <RouterLink class="dashboard-surface__task-link" :to="{ path: '/workflow', query: { tab: 'editor', task: nextMissionTask.id } }">
                    <UIcon name="play_circle" />{{ nextMissionTask.title }}
                  </RouterLink>
                </div>
              </div>
              <p v-else class="dashboard-surface__empty">Select a mission from Workflow to see progress here.</p>
            </div>
          </section>

          <section v-if="wf.binders.length" class="dashboard-surface__section" aria-labelledby="dashboard-binder-heading">
            <div class="dashboard-surface__section-header">
              <h2 id="dashboard-binder-heading" class="dashboard-surface__section-title">
                <button type="button" class="usx-btn dashboard-surface__disclosure"
                  :aria-expanded="!collapsed.binder" aria-controls="dashboard-binder-content"
                  @click="collapsed.binder = !collapsed.binder">
                  <UIcon :name="collapsed.binder ? 'chevron_right' : 'expand_more'" aria-hidden="true" />
                  Binder
                </button>
              </h2>
              <RouterLink class="usx-btn dashboard-surface__header-action" to="/workflow?tab=binder"
                aria-label="Open Binders" title="Open Binders">
                <UIcon name="open_in_new" aria-hidden="true" />
              </RouterLink>
            </div>
            <div v-show="!collapsed.binder" id="dashboard-binder-content" class="dashboard-surface__widget-content">
              <div v-if="activeBinder" class="dashboard-surface__binder">
                <h3>{{ activeBinder.title || activeBinder.id }}</h3>
                <p class="dashboard-surface__binder-meta">
                  <span class="binder-status-badge" :class="`binder-status-badge--${activeBinder.state || 'draft_brief'}`">{{ (activeBinder.state || 'draft_brief').replaceAll('_', ' ') }}</span>
                  <span>{{ activeBinderTaskCount }} tasks · {{ activeBinder.documents?.length || 0 }} docs</span>
                </p>
                <div class="dashboard-surface__binder-actions">
                  <RouterLink class="usx-btn" :to="{ path: '/workflow', query: { tab: 'binder', binder: activeBinder.id } }"><UIcon name="book" />Open Binder</RouterLink>
                  <RouterLink class="usx-btn" :to="{ path: '/workflow', query: { tab: 'editor', binder: activeBinder.id, document: 'draft' } }"><UIcon name="edit" />Draft</RouterLink>
                  <RouterLink v-if="true" class="usx-btn" :to="{ path: '/workflow', query: { tab: 'editor', binder: activeBinder.id, document: 'brief' } }"><UIcon name="description" />Brief</RouterLink>
                </div>
              </div>
              <div v-else class="dashboard-surface__binder-list">
                <button
                  v-for="binder in recentBinders"
                  :key="binder.id"
                  class="usx-btn dashboard-surface__binder-item"
                  @click="selectBinder(binder.id)"
                >
                  <UIcon name="book" />
                  <span>{{ binder.title || binder.id }}</span>
                  <span class="dashboard-surface__binder-count">{{ binderTaskCount(binder.id) }} tasks</span>
                </button>
              </div>
            </div>
          </section>

          <section class="dashboard-surface__section" aria-labelledby="dashboard-research-heading">
            <div class="dashboard-surface__section-header">
              <h2 id="dashboard-research-heading" class="dashboard-surface__section-title">
                <button type="button" class="usx-btn dashboard-surface__disclosure"
                  :aria-expanded="!collapsed.research" aria-controls="dashboard-research-content"
                  @click="collapsed.research = !collapsed.research">
                  <UIcon :name="collapsed.research ? 'chevron_right' : 'expand_more'" aria-hidden="true" />
                  Research
                </button>
              </h2>
              <RouterLink class="usx-btn dashboard-surface__header-action" to="/workflow?tab=mission-control&amp;intake=quick"
                aria-label="Start research" title="Start research">
                <UIcon name="search" aria-hidden="true" />
              </RouterLink>
            </div>
            <div v-show="!collapsed.research" id="dashboard-research-content" class="dashboard-surface__widget-content">
              <dl class="dashboard-surface__stats">
                <div class="dashboard-surface__stat">
                  <dt>Research jobs</dt>
                  <dd>{{ researchJobCount ?? "—" }}</dd>
                </div>
                <div class="dashboard-surface__stat">
                  <dt>Research gaps</dt>
                  <dd>{{ researchGapCount ?? "—" }}</dd>
                </div>
              </dl>
            </div>
          </section>

        </div>

        <nav v-if="activeHubTab === 'dashboard'" class="dashboard-surface__action-grid" aria-label="Quick actions">
          <RouterLink class="usx-btn usx-btn--primary" to="/workflow?tab=mission-control"><UIcon name="flag" aria-hidden="true" />New Mission</RouterLink>
          <RouterLink class="usx-btn" to="/workflow?tab=tasks"><UIcon name="checklist" aria-hidden="true" />Task List</RouterLink>
          <RouterLink class="usx-btn" to="/workflow?tab=editor"><UIcon name="diamond" aria-hidden="true" />Editor</RouterLink>
          <RouterLink class="usx-btn" to="/ucode"><UIcon name="grid" aria-hidden="true" />uCode</RouterLink>
        </nav>

        <section
          v-if="activeHubTab === 'dashboard' && cardReportIssues.length"
          class="dashboard-surface__section dashboard-surface__card-issues"
          aria-label="Installed cards that need attention"
        >
          <h2 class="dashboard-surface__section-title">Cards that need attention</h2>
          <p class="dashboard-surface__card-issues-note">
            These installed cards are not shown on the dashboard because uCore cannot honour them as declared:
          </p>
          <ul class="dashboard-surface__card-issues-list">
            <li v-for="issue in cardReportIssues" :key="issue.text">
              <UIcon name="warning" aria-hidden="true" />
              <span>{{ issue.text }}</span>
            </li>
          </ul>
        </section>

        <template v-if="activeHubTab === 'dashboard' && showSurfaceCards">
          <CardMatrixRecipeView :recipe="cardMatrixRecipe" />
        </template>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * @component DashboardSurface
 * @description Mission Control — surface hub dashboard with surface cards and hub navigation.
 * Ported from DashboardSurface.tsx (React).
 * Enhanced with Dev Mode filtering — dev-only surfaces hidden when Dev Mode is off.
 * Now composes Mission context + Binder content + Research.
 * @category surfaces
 * @usage Routed at '/' — default landing page.
 */
import { ref, reactive, computed, watch, onMounted } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useSettingsStore } from "../../stores/settings";
import { useShellStore } from "../../stores/shell";
import { useExtensionStore } from "../../stores/extensions";
import { useWorkflowStore } from "../../stores/workflow";
import {
  fetchUiHubCards,
  type UiHubCard,
  type UiHubCardReport,
} from "../../api/uiHubCards";
import { ucoreApi } from "../../api/client";
import SurfaceCard from "../../skills/molecules/SurfaceCard.vue";
import SurfaceTabNav from "../../skills/molecules/SurfaceTabNav.vue";
import UIcon from "../../skills/atoms/UIcon.vue";
import UBadge from "../../skills/atoms/UBadge.vue";
import { listResearchGaps, listResearchJobs } from "../browserui/ApiBridge";
import CardMatrixRecipeView from "../../recipes/components/CardMatrixRecipeView.vue";
import SocialDashboardPanel from "./SocialDashboardPanel.vue";
import type { CardMatrixRecipe } from "../../recipes/recipes";

const router = useRouter();
const route = useRoute();
const collapsed = reactive({ mission: false, binder: false, research: false });
const shell = useShellStore();
const extStore = useExtensionStore();
const wf = useWorkflowStore();

const showSurfaceCards = ref(true);

// Hub navigation tabs — core + running surfaces
const HUB_TABS = [
  { id: "dashboard", label: "Dashboard", icon: "home" },
  { id: "workflow", label: "Workflow", icon: "schedule" },
  { id: "server", label: "Server", icon: "dns" },
  { id: "snackbar", label: "Snackbar", icon: "storefront" },
  { id: "system", label: "System", icon: "settings" },
  { id: "social", label: "Social", icon: "share" },
];

const activeHubTab = ref(String(route.query.tab) === "social" ? "social" : "dashboard");

const visibleHubTabs = computed(() => HUB_TABS);

watch(activeHubTab, (tabId) => {
  if (!tabId) return;
  if (tabId === "dashboard") {
    if (route.query.tab) void router.replace({ path: "/", query: {} });
    return;
  }
  if (tabId === "social") {
    if (route.query.tab !== "social") void router.replace({ path: "/", query: { tab: "social" } });
    return;
  }
  const routes: Record<string, string> = {
    workflow: "/workflow?tab=tasks",
    snackbar: "/snackbar",
    server: "/server",
    system: "/system",
  };
  const path = routes[tabId];
  if (path) router.push(path);
});

watch(() => route.query.tab, (tab) => {
  activeHubTab.value = tab === "social" ? "social" : "dashboard";
});

// Active mission (from workflow store)
const activeMission = computed(() => wf.missions.find(m => m.id === wf.activeMissionId));

const activeMissionProgress = computed(() => ({
  completed: wf.missionTasks.filter(t => t.status === 'completed').length,
  total: wf.missionTasks.length,
}));

const nextMissionTask = computed(() => {
  if (!activeMission.value) return null;
  return [...wf.missionTasks]
    .filter(t => ['todo', 'in-progress', 'review'].includes(t.status))
    .sort((a, b) => (a.status === 'in-progress' ? -1 : b.status === 'in-progress' ? 1 : a.title.localeCompare(b.title)))[0] || null;
});

// Active binder
const activeBinder = computed(() => wf.binders.find(b => b.id === wf.activeBinderId));

const activeBinderTaskCount = computed(() => {
  if (!activeBinder.value) return 0;
  return wf.tasks.filter(t => t.binder === activeBinder.value!.id).length;
});

const binderTaskCount = (binderId: string) => {
  return wf.tasks.filter(t => t.binder === binderId).length;
};

const recentBinders = computed(() => {
  return [...wf.binders]
    .sort((a, b) => (b.title || '').localeCompare(a.title || ''))
    .slice(0, 5);
});

function selectBinder(binderId: string) {
  wf.showBinder(binderId);
  router.push({ path: "/workflow", query: { tab: "binder", binder: binderId } });
}

const researchJobCount = ref<number | null>(null);
const researchGapCount = ref<number | null>(null);

watch(() => wf.activeBinderId, async (binderId, _previous, onCleanup) => {
  let current = true;
  onCleanup(() => { current = false; });
  researchJobCount.value = null;
  const jobs = await listResearchJobs(undefined, binderId || undefined).catch(() => null);
  if (current) researchJobCount.value = jobs?.length ?? null;
}, { immediate: true });

// Surface cards — driven by extension store: required OR running
const SURFACE_CARD_DATA: Record<
  string,
  {
    title: string;
    description: string;
    icon: string;
    route: string;
    color: string;
  }
> = {
  workflow: {
    title: "Workflow",
    description: "Tasks, missions and files",
    icon: "flag",
    route: "/workflow?tab=mission-control",
    color: "var(--usx-color-primary)",
  },
  engineering: {
    title: "Engineering",
    description: "Development board and approvals",
    icon: "terminal",
    route: "http://127.0.0.1:3486/?board=ucore",
    color: "var(--usx-color-primary)",
  },
  ucode: {
    title: "uCode",
    description: "Coding and graphics",
    icon: "grid",
    route: "/ucode",
    color: "var(--usx-color-success)",
  },
  server: { title: "Server", description: "Local infrastructure and storage", icon: "dns", route: "/server", color: "var(--usx-color-info)" },
  snackbar: {
    title: "Snackbar",
    description: "Services and automation",
    icon: "dns",
    route: "/snackbar",
    color: "var(--usx-color-warning)",
  },
  system: {
    title: "System",
    description: "Settings and tools",
    icon: "settings",
    route: "/system",
    color: "var(--usx-color-on-surface-muted)",
  },
  documentation: {
    title: "Knowledge",
    description: "Guides",
    icon: "menu_book",
    route: "/documentation",
    color: "var(--usx-color-accent)",
  },
  browserui: {
    title: "Research",
    description: "Start with a research question",
    icon: "language",
    route: "/workflow?tab=mission-control&intake=quick",
    color: "var(--usx-color-info)",
  },
  groovebox: {
    title: "Groovebox",
    description: "Make music",
    icon: "music_note",
    route: "/groovebox",
    color: "var(--usx-color-warning)",
  },
  sonic: {
    title: "Sonic",
    description: "Prepare bootable USB drives",
    icon: "usb",
    route: "/sonic",
    color: "var(--usx-color-success)",
  },
  markdown: {
    title: "Editor",
    description: "Write and edit files",
    icon: "diamond",
    route: "/workflow?tab=editor",
    color: "var(--usx-color-primary)",
  },
  dreamscape: {
    title: "Daily rhythm",
    description: "Daily planning and reflection",
    icon: "psychology",
    route: "/workflow?tab=mission-control",
    color: "var(--usx-color-accent)",
  },
  google: {
    title: "Google Workspace",
    description: "Google accounts, collections and AI Studio",
    icon: "cloud",
    route: "/google",
    color: "var(--usx-color-info)",
  },
  apple: {
    title: "Apple Workspace",
    description: "Mac apps, collections and account snapshots",
    icon: "computer",
    route: "/apple",
    color: "var(--usx-color-info)",
  },
  banana: {
    title: "uCode+ Studio",
    description: "Spatial & vector graphics, image generation",
    icon: "image",
    route: "/ucode-plus",
    color: "var(--usx-color-warning)",
  },
  homenook: {
    title: "HomeNook",
    description: "Linux Steam gaming and media",
    icon: "tv",
    route: "/homenook",
    color: "var(--usx-color-info)",
  },
  bitchat: {
    title: "BitChat",
    description: "Nearby messaging",
    icon: "forum",
    route: "/bitchat",
    color: "var(--usx-color-success)",
  },
};

const displaySettings = useSettingsStore();
const advancedSurfaceIds = new Set(["snackbar", "banana"]);
const visibleSurfaces = computed(() => {
  const cards: Array<{
    id: string;
    title: string;
    description: string;
    icon: string;
    route: string;
    color: string;
    status?: "running" | "stopped" | "error";
  }> = [];

  // Always show core surfaces + running optional surfaces
  const seen = new Set<string>();
  for (const surface of extStore.visibleSurfaces) {
    // Chat is a global widget, not a dedicated navigable surface.
    if (surface.manifest.id === "intelligence") continue;
    const card = SURFACE_CARD_DATA[surface.manifest.id];
    if (card) {
      cards.push({
        id: surface.manifest.id,
        ...card,
        status: surface.status === "running" ? "running" : undefined,
      });
      seen.add(surface.manifest.id);
    }
  }
  for (const id of ["documentation", "workflow", "system", "engineering", "browserui"]) {
    if (!seen.has(id) && SURFACE_CARD_DATA[id]) cards.push({ id, ...SURFACE_CARD_DATA[id] });
  }
  // Built-in first-class surfaces: guard against catalogue duplicates
  if (!seen.has("google")) {
    cards.push({ id: "google", ...SURFACE_CARD_DATA.google });
  }
  if (!seen.has("apple")) {
    cards.push({ id: "apple", ...SURFACE_CARD_DATA.apple });
  }
  if (!seen.has("banana")) {
    cards.push({ id: "banana", ...SURFACE_CARD_DATA.banana });
  }
  if (!seen.has("sonic")) {
    cards.push({ id: "sonic", ...SURFACE_CARD_DATA.sonic });
  }
  if (!seen.has("homenook")) {
    cards.push({ id: "homenook", ...SURFACE_CARD_DATA.homenook });
  }
  if (!seen.has("bitchat")) {
    cards.push({ id: "bitchat", ...SURFACE_CARD_DATA.bitchat });
  }
  // Always show Markdown Editor card
  cards.push({ id: "markdown", ...SURFACE_CARD_DATA.markdown });

  if (!seen.has("ucode")) cards.push({ id: "ucode", ...SURFACE_CARD_DATA.ucode });
  return cards.filter(card => displaySettings.advancedView || !advancedSurfaceIds.has(card.id));
});

/**
 * Cards declared outside uCore (`$UDOS_HOME/ui-hub/cards/*.json`).
 *
 * A product owns its card in its own repository: uCore carries no name, route or
 * icon for it. They are appended after the built-in surfaces and skipped when a
 * built-in already occupies the same route, so a stale card can never shadow a
 * surface uCore really serves.
 */
const declaredCards = ref<UiHubCard[]>([]);

const cardReport = ref<UiHubCardReport>({ cards: [], invalid: [], conflicts: [], unavailable: false });

/**
 * Why an installed card is not on the dashboard, in the operator's words.
 *
 * The API reports invalid cards and route conflicts precisely so they are
 * never a silent absence ("the Social card just does not appear"); the
 * dashboard surfaces each one by file/id with its problems instead of
 * discarding the report.
 */
const cardReportIssues = computed(() => {
  const issues: Array<{ text: string }> = [];
  if (cardReport.value.unavailable) {
    issues.push({
      text: "Installed cards unavailable: the uCore backend did not answer the card report (GET /api/ui-hub/cards), so any installed card (for example Social) cannot be shown here. Built-in surfaces are unaffected; start or restart the backend from the current checkout and reload.",
    });
  }
  for (const entry of cardReport.value.invalid) {
    issues.push({
      text: `${entry.file}: ${entry.problems.join("; ") || "invalid card"}`,
    });
  }
  for (const conflict of cardReport.value.conflicts) {
    issues.push({
      text: `${conflict.id} (${conflict.route}) is held by ${conflict.held_by}`,
    });
  }
  return issues;
});

onMounted(() => {
  void fetchUiHubCards().then((report) => {
    cardReport.value = report;
    declaredCards.value = report.cards;
  });
  void listResearchGaps().then((gaps) => {
    researchGapCount.value = gaps.length;
  }).catch(() => {
    researchGapCount.value = null;
  });
});

const surfaceCards = computed(() => {
  const taken = new Set(
    visibleSurfaces.value.map((card) => card.route.split(/[?#]/)[0]),
  );
  const extra = declaredCards.value
    .filter((card) => !taken.has(card.route.split(/[?#]/)[0]))
    .map((card) => ({
      id: card.id,
      title: card.title,
      description: card.description || "",
      icon: card.icon,
      route: card.route,
      color: card.color || "var(--usx-color-primary)",
    }));
  return [...visibleSurfaces.value, ...extra];
});

// Card Matrix Recipe for Dashboard surfaces
const cardMatrixRecipe = computed<CardMatrixRecipe>(() => ({
  id: 'dashboard-surfaces-matrix',
  recipe: 'card-matrix',
  paradigm: 'usx',
  version: 1,
  title: 'Installed Surfaces',
  description: 'Available uCore surfaces and extensions',
  cards: surfaceCards.value.map(surface => {
    const s = surface as { status?: string; color?: string };
    return {
      id: surface.id,
      title: surface.title,
      description: surface.description,
      icon: surface.icon,
      metric: s.status === 'running' ? 'Running' : 'Available',
      tag: s.color?.includes('primary') ? 'Core' : s.color?.includes('success') ? 'Active' : s.color?.includes('warning') ? 'Extension' : 'Service',
      actions: [{ label: 'Open', primary: true, to: surface.route }],
    };
  }),
}));

// Active extensions to show as cards below the main surfaces
const activeExtensions = computed(() => {
  // Infrastructure stays in Server/Settings. Only launch distinct, running surfaces.
  return extStore.all
    .filter(
      (e) =>
        displaySettings.advancedView &&
        e.manifest.kind === "plugin" &&
        Boolean(e.manifest.route) &&
        !visibleSurfaces.value.some(
          (card) => card.route.split(/[?#]/)[0] === e.manifest.route?.split(/[?#]/)[0],
        ) &&
        e.status === "running",
    )
    .map((e) => ({
      id: e.manifest.id,
      title: e.manifest.name,
      description: e.manifest.description || "Installed extension",
      icon: e.manifest.icon || "extension",
      route: e.manifest.route!,
      color: "var(--usx-color-primary)",
      status: e.status as "running" | "stopped" | "error",
    }));
});

const syncState = ref<{
  ok?: boolean;
  timestamp?: string | null;
  apple_sync?: {
    reminders?: { available?: boolean; bidirectional?: boolean };
    notes?: { available?: boolean; bidirectional?: boolean };
    mail?: { available?: boolean; bidirectional?: boolean };
    messages?: { available?: boolean; bidirectional?: boolean };
  } | null;
  google_drive?: {
    configured?: boolean;
    vault_path?: string;
    vault_exists?: boolean;
    cloud_storage_detected?: boolean;
  } | null;
  bitchat_mesh?: {
    active?: boolean;
    local_peer_id?: string;
    online_peers?: number;
  } | null;
}>({
  ok: true,
  timestamp: null,
  apple_sync: null,
  google_drive: null,
  bitchat_mesh: null,
});

const connectionSetupNeeded = ref(false);
onMounted(async () => {
  try {
    const response = await fetch('/api/connections');
    if (response.ok) { const data=await response.json(); connectionSetupNeeded.value=!data.setup.completed; }
  } catch { /* Existing local workspace remains usable offline. */ }
});
onMounted(() => {
  void extStore.fetchCatalogue();
});

function navigate(route: string) {
  if (route.startsWith("http")) {
    window.open(route, "_blank");
    return;
  }

  // Normalize workflow navigation so UIHub cards always open the intended tab.
  if (route.startsWith("/workflow")) {
    const url = new URL(route, window.location.origin);
    const tab = (url.searchParams.get("tab") || "mission-control").trim();
    router.push({ path: "/workflow", query: { tab } });
    return;
  }

  router.push(route);
}
</script>

<style scoped>
.dashboard-surface {
  display: grid;
  gap: var(--usx-spacing-md);
  max-width: var(--usx-max-width);
  margin: 0 auto;
  width: 100%;
  box-sizing: border-box;
}

.dashboard-surface__title {
  font-size: var(--usx-font-size-3xl);
  font-weight: var(--usx-font-weight-bold);
  margin: 0;
  color: var(--usx-color-on-surface);
}

.dashboard-surface__widgets {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 24rem), 1fr));
  gap: var(--usx-spacing-sm);
  align-items: start;
}
.dashboard-surface__section {
  min-width: 0;
  margin: 0;
  padding: var(--usx-spacing-md);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-md);
  background: var(--usx-color-surface);
}
.dashboard-surface__section-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--usx-spacing-sm);
  flex-wrap: wrap;
}

.dashboard-surface__section-title {
  font-size: var(--usx-font-size-xl);
  font-weight: var(--usx-font-weight-semibold);
  color: var(--usx-color-on-surface-muted);
  margin: 0;

}

.dashboard-surface__stats {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 8rem), 1fr));
  gap: var(--usx-spacing-sm);
  margin: 0;
}

.dashboard-surface__stat {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--usx-spacing-xs);
  padding: var(--usx-spacing-sm) var(--usx-spacing-md);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-md);
  background: var(--usx-color-surface);
}

.dashboard-surface__stat dt {
  color: var(--usx-color-on-surface-muted);
  font-size: var(--usx-font-size-sm);
}

.dashboard-surface__stat dd {
  margin: 0;
  font-size: var(--usx-font-size-xl);
  font-weight: var(--usx-font-weight-semibold);
  font-variant-numeric: tabular-nums;
}

.dashboard-surface__mission h3 {
  margin: 0 0 var(--usx-spacing-sm);
  font-size: var(--usx-font-size-lg);
}

.dashboard-surface__mission-meta {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-sm);
  margin-bottom: var(--usx-spacing-sm);
  flex-wrap: wrap;
}

.mission-status-badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: var(--usx-radius-full);
  font-size: var(--usx-font-size-xs);
  font-weight: var(--usx-font-weight-medium);
  text-transform: capitalize;
}

.mission-status-badge--active { background: var(--usx-color-primary); color: var(--usx-color-on-primary); }
.mission-status-badge--completed { background: var(--usx-color-success); color: var(--usx-color-on-success); }
.mission-status-badge--archived { background: var(--usx-color-on-surface-muted); color: var(--usx-color-surface); }
.mission-status-badge--planning { background: var(--usx-color-info); color: var(--usx-color-on-info); }

.dashboard-surface__mission-desc {
  color: var(--usx-color-on-surface-muted);
  margin-bottom: var(--usx-spacing-md);
}

.dashboard-surface__mission-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--usx-spacing-sm);
  margin-bottom: var(--usx-spacing-md);
}

.dashboard-surface__next-task {
  padding-top: var(--usx-spacing-md);
  border-top: 1px solid var(--usx-color-border);
}

.dashboard-surface__task-link {
  display: inline-flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  margin-left: var(--usx-spacing-sm);
  color: var(--usx-color-primary);
  text-decoration: none;
}

.dashboard-surface__binder h3 {
  margin: 0 0 var(--usx-spacing-sm);
  font-size: var(--usx-font-size-lg);
}

.dashboard-surface__binder-meta {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-sm);
  margin-bottom: var(--usx-spacing-md);
  flex-wrap: wrap;
}

.binder-status-badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: var(--usx-radius-full);
  font-size: var(--usx-font-size-xs);
  font-weight: var(--usx-font-weight-medium);
  text-transform: capitalize;
}

.binder-status-badge--draft_brief { background: var(--usx-color-surface-variant); color: var(--usx-color-on-surface-muted); }
.binder-status-badge--planned { background: var(--usx-color-info); color: var(--usx-color-on-info); }
.binder-status-badge--authorised { background: var(--usx-color-warning); color: var(--usx-color-on-warning); }
.binder-status-badge--running { background: var(--usx-color-primary); color: var(--usx-color-on-primary); }
.binder-status-badge--blocked { background: var(--usx-color-danger); color: var(--usx-color-on-danger); }
.binder-status-badge--completed { background: var(--usx-color-success); color: var(--usx-color-on-success); }
.binder-status-badge--accepted { background: var(--usx-color-success); color: var(--usx-color-on-success); }

.dashboard-surface__binder-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--usx-spacing-sm);
}

.dashboard-surface__binder-list {
  display: flex;
  flex-wrap: wrap;
  gap: var(--usx-spacing-sm);
}

.dashboard-surface__binder-item {
  display: inline-flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  padding: var(--usx-spacing-sm) var(--usx-spacing-md);
  border: 1px solid var(--usx-color-border);
  border-radius: var(--usx-radius-md);
  background: var(--usx-color-surface);
  color: var(--usx-color-on-surface);
  text-align: left;
}

.dashboard-surface__binder-item:hover {
  border-color: var(--usx-color-primary);
  background: var(--usx-color-surface-hover);
}

.dashboard-surface__binder-count {
  margin-left: auto;
  font-size: var(--usx-font-size-xs);
  color: var(--usx-color-on-surface-muted);
}

.dashboard-surface__widget-content { margin-block-start: var(--usx-spacing-sm); }

.dashboard-surface__disclosure.usx-btn {
  display: inline-flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  min-block-size: 2.75rem;
  margin: 0;
  padding: 0 var(--usx-spacing-xs);
  border-color: transparent;
  background: transparent;
  font: inherit;
  color: inherit;
}

.dashboard-surface__disclosure.usx-btn:hover {
  background: var(--usx-color-surface-variant);
  color: var(--usx-color-on-surface);
}

.dashboard-surface__action-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 8rem), 1fr));
  gap: var(--usx-spacing-sm);
}
.dashboard-surface__action-grid > .usx-btn {
  display: flex;
  justify-content: flex-start;
  gap: var(--usx-spacing-sm);
  margin: 0;
  padding-inline: var(--usx-spacing-sm);
  text-decoration: none;
  text-align: start;
  white-space: normal;
}
.dashboard-surface__header-action.usx-btn {
  display: inline-grid;
  place-items: center;
  flex-shrink: 0;
  inline-size: 2.75rem;
  block-size: 2.75rem;
  padding: 0;
  margin: 0;
}

.dashboard-surface__widgets a.usx-btn { text-decoration: none; }
.dashboard-surface :is(.dashboard-surface__widgets, .dashboard-surface__action-grid) .usx-btn:focus { box-shadow: none; }
.dashboard-surface :is(.dashboard-surface__widgets, .dashboard-surface__action-grid) .usx-btn:focus-visible {
  border-color: transparent;
  outline: var(--usx-border-width-thick) solid var(--usx-color-primary);
  outline-offset: calc(-1 * var(--usx-border-width-thick));
}

.dashboard-surface__empty {
  color: var(--usx-color-on-surface-muted);
  font-style: italic;
  padding: var(--usx-spacing-md);
}

/* ── Sync Card ───────────────────────────── */

.dashboard-sync-card {
  margin-bottom: var(--usx-spacing-xl);
  padding: var(--usx-spacing-md);
  background: var(--usx-color-surface);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-lg);
  box-shadow: 0 1px 3px color-mix(in srgb, var(--usx-color-scrim) 4%, transparent);
}

.dashboard-sync-card__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--usx-spacing-sm);
  margin-bottom: var(--usx-spacing-md);
  padding-bottom: var(--usx-spacing-xs);
  border-bottom: var(--usx-border-width) solid var(--usx-color-border);
  flex-wrap: wrap;
}

.dashboard-sync-card__title {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-sm);
}

.dashboard-sync-card__title h3 {
  margin: 0;
  font-size: var(--usx-font-size-base);
  font-weight: 600;
  color: var(--usx-color-on-surface);
}

.dashboard-sync-card__dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--usx-color-on-surface-muted);
  display: inline-block;
  transition: background-color 0.2s ease;
}

.dashboard-sync-card__dot--active {
  background: var(--usx-color-success);
  box-shadow: 0 0 6px var(--usx-color-success);
}

.dashboard-sync-card__actions {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-sm);
}

.dashboard-sync-card__time {
  font-size: var(--usx-font-size-xs);
  color: var(--usx-color-on-surface-muted);
}

.dashboard-sync-card__grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: var(--usx-spacing-md);
}

.dashboard-sync-item {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-sm);
  padding: var(--usx-spacing-sm) var(--usx-spacing-md);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-md);
  background: var(--usx-color-surface-variant);
}

.dashboard-sync-item__icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border-radius: var(--usx-radius-sm);
  background: var(--usx-color-surface);
  color: var(--usx-color-primary);
  flex-shrink: 0;
}

.dashboard-sync-item__info {
  display: flex;
  flex-direction: column;
  gap: 2px;
  flex: 1;
  min-width: 0;
}

.dashboard-sync-item__label {
  font-size: var(--usx-font-size-xs);
  font-weight: 600;
  color: var(--usx-color-on-surface);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.dashboard-sync-item__detail {
  font-size: 0.7rem;
  color: var(--usx-color-on-surface-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.dashboard-spin {
  animation: dashboard-spin 1s linear infinite;
}

@keyframes dashboard-spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

.dashboard-surface__grid-inner {
  --dashboard-column-min: calc(var(--usx-touch-min) * 8);
  --dashboard-column-max: 3;
  display: grid;
  grid-template-columns: repeat(
    auto-fit,
    minmax(min(100%, var(--dashboard-column-min)), 1fr)
  );
  width: 100%;
  gap: var(--usx-spacing-md);
  min-width: 0;
}

.dashboard-surface__grid-inner--extensions {
  --dashboard-column-min: calc(var(--usx-touch-min) * 10);
  opacity: 0.85;
}

.dashboard-setup { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; margin:12px; padding:12px; border:1px solid var(--usx-color-border); border-radius:var(--usx-radius-sm); font-size:var(--usx-font-size-sm); }
.dashboard-setup .usx-btn { min-height:32px; margin:0; padding:4px 8px; }

.dashboard-surface__card-issues-note { color: var(--usx-color-on-surface-muted); margin: var(--usx-spacing-xs) 0 var(--usx-spacing-sm); }
.dashboard-surface__card-issues-list { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--usx-spacing-xs); }
.dashboard-surface__card-issues-list li { display: flex; align-items: flex-start; gap: var(--usx-spacing-xs); overflow-wrap: anywhere; }
</style>
