<template>
  <div class="sonic-surface-wrapper">
    <header class="sonic-header">
      <div class="sonic-header__title-group">
        <h1 class="sonic-header__title">SonicScrewdriver</h1>
        <p>Hardware revival diagnostics and offline library</p>
      </div>
      <nav class="sonic-header__actions" aria-label="Sonic links">
        <RouterLink class="usx-btn usx-btn--sm usx-btn--secondary" to="/teletext?page=600">
          <UIcon name="tv" aria-hidden="true" />
          <span>Software Library &amp; Depot · P600</span>
        </RouterLink>
        <RouterLink class="usx-btn usx-btn--sm usx-btn--secondary" to="/teletext?page=100">
          <UIcon name="list_alt" aria-hidden="true" />
          <span>Teletext index · P100</span>
        </RouterLink>
        <a
          class="usx-btn usx-btn--sm usx-btn--secondary"
          href="https://github.com/fredporter/SonicScrewdriver"
          target="_blank"
          rel="noopener noreferrer"
          title="Open SonicScrewdriver on GitHub"
        >
          <UIcon name="open_in_new" />
          <span>GitHub</span>
        </a>
      </nav>
    </header>

    <div class="sonic-surface-body">
      <section class="sonic-card">
        <div class="sonic-card-header"><h2>Classic Modern Mint</h2></div>
        <p>Cinnamon Full targets workstation hardware. Xfce Light targets older PCs and selected Intel Macs.</p>
        <p>Apple Silicon runs uDos natively on macOS. Sonic's Linux profiles target PC x86_64, Intel Mac and ARM SBC hardware — never a Linux install on Apple Silicon.</p>
        <p>When Sonic is not installed on this host, its catalogue and hardware assessment report unavailable; nothing here fabricates a result.</p>
      </section>
      <p class="sonic-cli-hint">CLI tools live in the SonicScrewdriver repository beside uCore; media creation and flashing belong to that repository, not this surface.</p>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * @component SonicScrewdriverSurface
 * @description uCore surface for SonicScrewdriver — hardware revival diagnostics and offline library.
 * @category surfaces
 * @usage Routed at '/sonic'
 */
import UIcon from '../../skills/atoms/UIcon.vue'
</script>

<style scoped>
.sonic-surface-wrapper {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-width: 0;
  overflow: auto;
  background: var(--usx-color-background);
  color: var(--usx-color-on-surface);
  font-family: var(--usx-font-family-sans);
}

.sonic-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--usx-spacing-sm);
  padding: var(--usx-spacing-md);
  border-block-end: var(--usx-border-width) solid var(--usx-color-border);
}

.sonic-header__actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--usx-spacing-xs);
}

.sonic-header__title-group {
  display: grid;
  gap: var(--usx-spacing-xs);
  min-width: 0;
  overflow-wrap: anywhere;
}

.sonic-header__title {
  font-size: var(--usx-font-size-xl);
  font-weight: var(--usx-font-weight-semibold);
}

.sonic-header__title,
.sonic-header p,
.sonic-card-header h2,
.sonic-cli-hint {
  margin: 0;
}

.sonic-header .usx-btn {
  display: inline-flex;
  align-items: center;
  gap: var(--usx-icon-gap);
  min-block-size: var(--usx-touch-min);
  padding: var(--usx-spacing-xs) var(--usx-spacing-sm);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-sm);
  background: var(--usx-color-surface);
  color: var(--usx-color-on-surface);
  font-size: var(--usx-font-size-sm);
  text-decoration: none;
  box-sizing: border-box;
}

.sonic-header .usx-btn:hover {
  border-color: var(--usx-color-primary);
}

.sonic-header .usx-btn:focus-visible {
  outline: 2px solid var(--usx-color-primary);
  outline-offset: 2px;
}

.sonic-surface-body,
.sonic-card {
  display: grid;
  gap: var(--usx-spacing-md);
  min-width: 0;
}

.sonic-surface-body { padding: var(--usx-spacing-md); }

.sonic-card {
  padding: var(--usx-spacing-md);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-sm);
  background: var(--usx-color-surface);
}

.sonic-card p { margin: 0; }
</style>
