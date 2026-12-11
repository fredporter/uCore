import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { UCORE_BASE } from "../api/base";

export interface Profile {
  id: string;
  name: string;
  role: string;
}

// Human role selector options (K09). Crypt/Drone/Tomb are device profiles
// (K14) and Ghost is retired — neither belongs in a human role selector.
// ``Sorceror`` is a migration alias only; the canonical spelling is Sorcerer.
export const ROLE_OPTIONS = ["Wizard", "Sorcerer", "Knight"] as const;

export type Role = typeof ROLE_OPTIONS[number];

/** K09 capability block from GET /api/identity/me (``human_roles``). */
export interface HumanCapabilities {
  missions_binders_personal: boolean;
  local_ollama: boolean;
  bitchat_local: boolean;
  read_global_knowledge: boolean;
  read_public_tombs: boolean;
  publish_local: boolean;
  submit_canon_proposals: boolean;
  edit_preferences: boolean;
  direct_web_cloud: boolean;
  direct_cloud_apis: boolean;
  cloud_models_agents_apis: boolean;
  publish_cloud: boolean;
  direct_google: boolean;
  manage_models: boolean;
  system_admin: boolean;
  open_hood: boolean;
  curate_canon: boolean;
  manage_domains: boolean;
  manage_knowledge_canon: boolean;
  manage_applications: boolean;
  grant_revoke: boolean;
}

/** Deny-by-default block used before the server capability block loads. */
export const NO_CAPABILITIES: HumanCapabilities = {
  missions_binders_personal: false,
  local_ollama: false,
  bitchat_local: false,
  read_global_knowledge: false,
  read_public_tombs: false,
  publish_local: false,
  submit_canon_proposals: false,
  edit_preferences: false,
  direct_web_cloud: false,
  direct_cloud_apis: false,
  cloud_models_agents_apis: false,
  publish_cloud: false,
  direct_google: false,
  manage_models: false,
  system_admin: false,
  open_hood: false,
  curate_canon: false,
  manage_domains: false,
  manage_knowledge_canon: false,
  manage_applications: false,
  grant_revoke: false,
};

export interface UserIdentity {
  user_id: string;
  codeword: string;
  install_id: string;
  device_name?: string;
  session_id: string;
  authenticated?: boolean;
  active_profile_id?: string;
  active_profile?: Profile | null;
  profiles?: Profile[];
  publishing_capabilities?: { manage_domains: boolean; publish_cloud: boolean; publish_local: boolean };
  human_roles?: HumanCapabilities;
}

// Ordinary new profiles default to Knight (K09 D2). A Wizard is retained
// only for the verified bootstrap owner, seeded server-side on first run.
export const DEFAULT_PROFILE: Profile = {
  id: "default",
  name: "Local User",
  role: "Knight" as Role,
};

export const useIdentityStore = defineStore("identity", () => {
  const identity = ref<UserIdentity | null>(null);
  const loading = ref(false);
  const error = ref("");

  const authenticated = computed(
    () => Boolean(identity.value?.user_id && identity.value?.authenticated !== false),
  );
  const activeProfile = computed(() => identity.value?.active_profile || null);
  const activeProfileId = computed(() => identity.value?.active_profile_id || "");
  const profiles = computed(() => identity.value?.profiles || []);
  const displayName = computed(
    () => identity.value?.active_profile?.name || identity.value?.codeword || identity.value?.user_id || "Local user",
  );
  const initials = computed(() => displayName.value.slice(0, 2).toUpperCase());
  // Server-authoritative K09 capabilities. Falls back to deny-all until
  // GET /api/identity/me loads; the Advanced display toggle never feeds
  // this (presentation compat data only, not authority).
  const capabilities = computed<HumanCapabilities>(() => identity.value?.human_roles ?? NO_CAPABILITIES);
  const canManageSystem = computed(() => capabilities.value.system_admin);
  const canGrantRevoke = computed(() => capabilities.value.grant_revoke);

  async function load() {
    loading.value = true;
    error.value = "";
    try {
      const response = await fetch(`${UCORE_BASE}/api/identity/me`, { signal: AbortSignal.timeout(3000) });
      if (!response.ok) throw new Error(`Identity returned ${response.status}`);
      identity.value = await response.json();
    } catch (exc) {
      identity.value = null;
      error.value = exc instanceof Error ? exc.message : "Identity unavailable";
    } finally {
      loading.value = false;
    }
  }

  async function switchProfile(profileId: string) {
    loading.value = true;
    error.value = "";
    try {
      const response = await fetch(`${UCORE_BASE}/api/identity/switch`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ profile_id: profileId }),
        signal: AbortSignal.timeout(3000),
      });
      if (!response.ok) throw new Error(`Switch profile returned ${response.status}`);
      const data = await response.json();
      if (data.identity) {
        identity.value = data.identity;
      }
    } catch (exc) {
      error.value = exc instanceof Error ? exc.message : "Failed to switch profile";
    } finally {
      loading.value = false;
    }
  }

  async function logout() {
    loading.value = true;
    error.value = "";
    try {
      const response = await fetch(`${UCORE_BASE}/api/identity/logout`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: AbortSignal.timeout(3000),
      });
      if (!response.ok) throw new Error(`Logout returned ${response.status}`);
      const data = await response.json();
      if (data.identity) {
        identity.value = data.identity;
      }
    } catch (exc) {
      error.value = exc instanceof Error ? exc.message : "Failed to logout";
    } finally {
      loading.value = false;
    }
  }

  async function login(profileId = "default") {
    loading.value = true;
    error.value = "";
    try {
      const response = await fetch(`${UCORE_BASE}/api/identity/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ profile_id: profileId }),
        signal: AbortSignal.timeout(3000),
      });
      if (!response.ok) throw new Error(`Login returned ${response.status}`);
      const data = await response.json();
      if (data.identity) {
        identity.value = data.identity;
      }
    } catch (exc) {
      error.value = exc instanceof Error ? exc.message : "Failed to login";
    } finally {
      loading.value = false;
    }
  }

  return {
    identity,
    loading,
    error,
    authenticated,
    activeProfile,
    activeProfileId,
    profiles,
    displayName,
    initials,
    capabilities,
    canManageSystem,
    canGrantRevoke,
    load,
    switchProfile,
    logout,
    login,
  };
});

