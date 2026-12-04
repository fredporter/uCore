<template>
  <div
    class="workspace-surface"
    :class="{ 'workspace-surface--vertical': shell.tabOrientation === 'vertical' }"
  >
    <SurfaceTabNav
      :model-value="activeTab"
      :tabs="tabs"
      :orientation="shell.tabOrientation"
      :aria-label="title"
      @update:model-value="selectTab"
      @toggle-orientation="shell.toggleTabOrientation()"
    />
    <div class="workspace-surface__content">
      <header class="workspace-surface__heading">
        <div>
          <p class="workspace-surface__kicker">Workspace</p>
          <h1>{{ title }}</h1>
          <p>{{ authority }}</p>
        </div>
        <RouterLink class="usx-btn" :to="{ name: 'vault-records' }">
          <UIcon name="folder_open" aria-hidden="true" /> Local records
        </RouterLink>
      </header>

      <section
        v-if="provider === 'linux'"
        class="workspace-surface__state"
        role="status"
        aria-labelledby="workspace-linux-heading"
      >
        <h2 id="workspace-linux-heading">Linux is unavailable until it is qualified</h2>
        <p>
          No Linux adapter is qualified, so this workspace lists no accounts, collections or
          records. Nothing is read, written or shown behind a guessed account.
        </p>
        <ul>
          <li>Local records stay in Vault; they are not a Linux provider collection.</li>
          <li>Google collections stay available through direct cloud sign-in in the Google workspace.</li>
          <li>Apple apps require macOS and appear in the Apple workspace only on that host.</li>
        </ul>
        <RouterLink class="usx-btn" to="/google">
          <UIcon name="cloud" aria-hidden="true" /> Open Google workspace
        </RouterLink>
      </section>

      <template v-else>
        <ConnectionsPanel
          v-if="activeTab === 'collections'"
          collection-only
          :provider-mode="providerMode"
          :browse-path="browsePath"
        />
        <ConnectionSettingsPanel
          v-else-if="activeTab === 'connections'"
          :provider-mode="providerMode"
        />
        <GoogleStudioSurface v-else-if="activeTab === 'studio'" />
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * @component WorkspaceSurface
 * @description One provider workspace — Google, Apple or Linux — composed from the
 * shared connection components. It owns no account state: a collection is browsed
 * only after an account is chosen, and Linux renders its unavailable state without
 * mounting any connection list.
 */
import { computed } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import SurfaceTabNav from '../../skills/molecules/SurfaceTabNav.vue';
import type { TabDef } from '../../skills/molecules/SurfaceTabNav.vue';
import UIcon from '../../skills/atoms/UIcon.vue';
import { useShellStore } from '../../stores/shell';
import ConnectionsPanel from '../system/ConnectionsPanel.vue';
import ConnectionSettingsPanel from '../system/ConnectionSettingsPanel.vue';
import GoogleStudioSurface from '../google/GoogleStudioSurface.vue';
import { workspacePath as pathFor, workspaceTab, type WorkspaceProvider } from '../../router/workspaceRoutes';

const props = defineProps<{ provider: WorkspaceProvider }>();
const shell = useShellStore();
const route = useRoute();
const router = useRouter();

const naming: Record<WorkspaceProvider, { title: string; authority: string }> = {
  google: {
    title: 'Google Workspace',
    authority:
      'Signed in through your own Google profile. uCore reads the collections and lists you choose and never picks an account for you.',
  },
  apple: {
    title: 'Apple Workspace',
    authority:
      'The apps on this Mac. macOS owns iCloud and account sync, and access is scoped to the host account the adapter runs as.',
  },
  linux: {
    title: 'Linux Workspace',
    authority:
      'A workspace only when a Linux adapter is qualified. Until then this page states what is unavailable instead of listing another platform’s accounts.',
  },
};

const tabLabels: TabDef[] = [
  { id: 'collections', label: 'Collections', icon: 'folder_open' },
  { id: 'connections', label: 'Connections', icon: 'link' },
  { id: 'studio', label: 'AI Studio', icon: 'cloud' },
];

const title = computed(() => naming[props.provider].title);
const authority = computed(() => naming[props.provider].authority);
const tabs = computed(() =>
  props.provider === 'google' ? tabLabels : tabLabels.filter(tab => tab.id !== 'studio'),
);
const activeTab = computed(() => workspaceTab(props.provider, route.query.tab));
const providerMode = computed(() =>
  props.provider === 'google' ? 'cloud' : props.provider === 'apple' ? 'local' : 'linux',
);
const browsePath = computed(() => pathFor(props.provider));

function selectTab(tab: string) {
  if (tab === activeTab.value) return;
  void router.replace({ path: route.path, query: { ...route.query, tab } });
}
</script>

<style scoped>
.workspace-surface { display: flex; flex-direction: column; min-width: 0; height: 100%; }
.workspace-surface--vertical { flex-direction: row; }
.workspace-surface__content {
  display: grid;
  gap: var(--usx-spacing-md);
  align-content: start;
  width: 100%;
  min-width: 0;
  padding: var(--usx-spacing-md);
  overflow: auto;
}
.workspace-surface__heading {
  display: flex;
  flex-wrap: wrap;
  align-items: start;
  justify-content: space-between;
  gap: var(--usx-spacing-sm);
  width: min(100%, 78rem);
  margin-inline: auto;
}
.workspace-surface__heading h1 { margin: 0; font-size: var(--usx-font-size-xl); line-height: 1.3; }
.workspace-surface__heading p { margin: 0; max-width: 52rem; color: var(--usx-color-on-surface-muted); line-height: 1.5; }
.workspace-surface__kicker { font-size: var(--usx-font-size-sm); text-transform: uppercase; letter-spacing: 0.08em; }
.workspace-surface__heading .usx-btn { display: inline-flex; align-items: center; gap: var(--usx-spacing-xs); min-height: 32px; margin: 0; padding: 4px 8px; font-size: var(--usx-font-size-sm); }
.workspace-surface__state {
  display: grid;
  gap: var(--usx-spacing-sm);
  width: min(100%, 78rem);
  margin-inline: auto;
  padding: var(--usx-spacing-md);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-lg);
  background: var(--usx-color-surface);
  overflow-wrap: anywhere;
}
.workspace-surface__state h2 { margin: 0; font-size: var(--usx-font-size-lg); line-height: 1.3; }
.workspace-surface__state p,
.workspace-surface__state li { margin: 0; color: var(--usx-color-on-surface-muted); line-height: 1.5; }
.workspace-surface__state ul { display: grid; gap: var(--usx-spacing-xs); margin: 0; padding-inline-start: 1.2rem; }
.workspace-surface__state .usx-btn { justify-self: start; display: inline-flex; align-items: center; gap: var(--usx-spacing-xs); min-height: 32px; margin: 0; padding: 4px 8px; font-size: var(--usx-font-size-sm); }
</style>
