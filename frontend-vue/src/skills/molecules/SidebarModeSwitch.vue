<template>
  <div class="sidebar-mode" role="group" aria-label="Sidebar content">
    <button v-for="mode in modes" :key="mode.id" class="usx-btn" :title="mode.label" :aria-label="mode.label" :aria-pressed="shell.sidebarMode === mode.id" @click="shell.setSidebarMode(mode.id)"><UIcon :name="mode.icon" aria-hidden="true" /></button>
  </div>
</template>
<script setup lang="ts">
import { useShellStore } from '../../stores/shell';
import UIcon from '../atoms/UIcon.vue';
const shell = useShellStore();
const modes = [{ id: 'vault', label: 'Vault', icon: 'folder_open' }, { id: 'workflow', label: 'List', icon: 'list_alt' }, { id: 'mission', label: 'Mission', icon: 'flag' }] as const;
</script>
<style scoped>
.sidebar-mode { display: flex; gap: 0; padding: var(--usx-spacing-sm); border-bottom: 1px solid var(--usx-color-border); flex-shrink: 0; }
.sidebar-mode .usx-btn { flex: 1; min-width: 0; padding: var(--usx-spacing-xs); font-size: var(--usx-font-size-sm); white-space: nowrap; height: 32px; min-height: 32px; margin: 0; border: 0; box-shadow: none; justify-content: center; }
.sidebar-mode .usx-btn :deep(.u-icon) { font-size: 16px; width: 16px; height: 16px; }
.sidebar-mode .usx-btn {
  background: var(--usx-color-on-surface);
  color: var(--usx-color-surface);
}
.sidebar-mode .usx-btn:hover,
.sidebar-mode .usx-btn[aria-pressed="true"] {
  background: var(--usx-color-primary);
  color: var(--usx-color-on-primary);
}
.sidebar-mode .usx-btn:focus-visible {
  z-index: 1;
  outline: 2px solid var(--usx-color-primary);
  outline-offset: -3px;
  outline-color: currentColor;
}
@media (max-width: 48rem) {
  .sidebar-mode { padding: var(--usx-spacing-xs) var(--usx-spacing-sm); }
}
</style>
