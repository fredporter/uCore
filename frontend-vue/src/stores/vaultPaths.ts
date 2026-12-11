/**
 * @module stores/vaultPaths
 * @description Configured vault roots for display copy.
 *
 * Surfaces that name a vault path in prose read the *effective* roots from
 * System - Vault Paths (`GET /api/system/vault-paths`) instead of
 * hard-coding a layout. The
 * documented defaults are used only until the configuration loads (and if
 * it fails), so first paint never shows a stale literal.
 */
import { defineStore } from "pinia";
import { ref } from "vue";
import { ucoreApi } from "../api/client";

/** Documented, unconfigured topology — mirrors backend settings defaults. */
export const DEFAULT_VAULT_PATH_DISPLAY = {
  user: "~/Documents/Vault",
  shared: "~/Documents/Shared",
  public: "~/Public",
} as const;

export type VaultPathKey = keyof typeof DEFAULT_VAULT_PATH_DISPLAY;

export const useVaultPathsStore = defineStore("vaultPaths", () => {
  const effective = ref<Record<VaultPathKey, string>>({
    ...DEFAULT_VAULT_PATH_DISPLAY,
  });
  const loaded = ref(false);
  let loading: Promise<void> | null = null;

  async function load(): Promise<void> {
    if (loaded.value) return;
    if (loading) return loading;
    loading = loadPaths();
    try {
      await loading;
    } finally {
      loading = null;
    }
  }

  async function loadPaths(): Promise<void> {
    try {
      const { data, ok } = await ucoreApi.vault.paths();
      if (ok && data?.effective) {
        effective.value = { ...effective.value, ...data.effective };
        loaded.value = true;
      }
    } catch {
      // Keep the documented defaults; the paths endpoint is best-effort here.
    }
  }

  return { effective, loaded, load };
});
