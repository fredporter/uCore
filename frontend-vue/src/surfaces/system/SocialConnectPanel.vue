<template>
  <section class="social-connect" aria-label="Social connection">
    <header class="social-heading">
      <h2>Social Connection — uSocialFeed</h2>
      <p class="social-subtitle">
        Connect uCore to your CogSend instance. This provisions a Cloudflare D1
        database and R2 bucket, then pushes your uCore secret-store values to
        the Worker so posts, accounts and media work.
      </p>
    </header>

    <div class="social-grid">
      <article class="social-card social-card--instance">
        <div class="social-card-head">
          <UIcon name="cloud" aria-hidden="true" />
          <span class="social-card-title">Cloudflare instance</span>
        </div>
        <dl class="social-status-list">
          <div class="social-status-row">
            <dt>Worker</dt>
            <dd class="system-mono">{{ workerName }}</dd>
          </div>
          <div class="social-status-row">
            <dt>D1 database</dt>
            <dd class="system-mono">{{ d1Database }}</dd>
          </div>
          <div class="social-status-row">
            <dt>R2 bucket (media)</dt>
            <dd class="system-mono">{{ r2Bucket }}</dd>
          </div>
          <div class="social-status-row">
            <dt>Status</dt>
            <dd>
              <UBadge :type="provisioned ? 'success' : 'warning'" size="sm"
                >{{ provisioned ? 'Provisioned' : 'Not provisioned' }}</UBadge
              >
            </dd>
          </div>
        </dl>
        <div class="social-actions">
          <button class="usx-btn usx-btn--primary" :disabled="busy || provisioned" @click="provisionInstance">
            <UIcon name="build" aria-hidden="true" /> Provision Cloudflare resources
          </button>
          <button class="usx-btn" :disabled="busy || !provisioned" @click="checkStatus">
            <UIcon name="refresh" aria-hidden="true" /> Check status
          </button>
        </div>
        <p v-if="provisionError" role="alert">{{ provisionError }}</p>
      </article>

      <article class="social-card social-card--secrets">
        <div class="social-card-head">
          <UIcon name="key" aria-hidden="true" />
          <span class="social-card-title">Worker secrets</span>
        </div>
        <p class="social-subtitle">
          Secrets are read from the uCore secret store and pushed to the Worker.
          Values are never returned to this form.
        </p>
        <table class="social-secret-table">
          <thead>
            <tr>
              <th>Secret</th>
              <th>Status</th>
              <th>Scope</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="secret in secrets" :key="secret.key">
              <td class="social-secret-key">{{ secret.key }}</td>
              <td>
                <UBadge :type="secret.source === 'store' ? 'success' : 'warning'" size="sm"
                  >{{ secret.source === 'store' ? 'Stored' : 'Missing' }}</UBadge
                >
              </td>
              <td><UBadge type="info" size="sm">{{ secret.scope }}</UBadge></td>
              <td class="social-secret-actions">
                <button v-if="secret.source === 'store'" class="system-edit-btn" @click="pushSecret(secret.key)" :disabled="busy">
                  Push to Worker
                </button>
                <button v-else class="system-edit-btn" @click="addSecret(secret.key)" :disabled="busy">
                  Add in Secret Store
                </button>
              </td>
            </tr>
          </tbody>
        </table>
        <div class="social-actions">
          <button class="usx-btn usx-btn--primary" :disabled="busy" @click="pushAllRequired">
            <UIcon name="save" aria-hidden="true" /> Push required secrets
          </button>
          <button class="usx-btn" :disabled="busy" @click="loadSecrets">
            <UIcon name="refresh" aria-hidden="true" /> Refresh
          </button>
        </div>
        <p v-if="secretError" role="alert">{{ secretError }}</p>
        <p v-if="secretSaved" role="status">{{ secretSaved }}</p>
      </article>

      <article class="social-card social-card--add">
        <div class="social-card-head">
          <UIcon name="add" aria-hidden="true" />
          <span class="social-card-title">Add a secret</span>
        </div>
        <p class="social-subtitle">
          Add a new secret to the uCore secret store. After saving, push it to
          the Worker from the secrets card above.
        </p>
        <form @submit.prevent="saveNewSecret" class="social-add-form">
          <label>
            Secret name
            <input v-model="newSecretKey" type="text" placeholder="APP_ENCRYPTION_KEY" class="system-var-input" />
          </label>
          <label>
            Secret value
            <input v-model="newSecretValue" type="password" placeholder="••••••••" class="system-var-input" />
          </label>
          <div class="social-actions">
            <button class="usx-btn usx-btn--primary" type="submit" :disabled="busy || savingNewSecret || !newSecretKey.trim() || !newSecretValue.trim()">
              <UIcon name="save" aria-hidden="true" />
              {{ savingNewSecret ? 'Saving…' : 'Save to store' }}
            </button>
            <button type="button" class="system-edit-btn" @click="newSecretKey = ''; newSecretValue = ''">
              Cancel
            </button>
          </div>
        </form>
      </article>
    </div>

    <p v-if="generalNotice" role="status">{{ generalNotice }}</p>
  </section>
</template>

<script setup lang="ts">
import { ref, computed, watch, onMounted } from "vue";
import { UCORE_BASE } from "../../api/base";
import UIcon from "../../skills/atoms/UIcon.vue";
import UBadge from "../../skills/atoms/UBadge.vue";

const WORKER_NAME = "usocialfeed";
const D1_DATABASE = "usocialfeed-db";
const R2_BUCKET = "usocialfeed-media";

const secrets = ref<Array<{
  key: string;
  source: "store" | "env" | "missing";
  scope: string;
  masked: string;
}>>([]);
const newSecretKey = ref("");
const newSecretValue = ref("");
const busy = ref(false);
const savingNewSecret = ref(false);
const provisioned = ref(false);
const provisionError = ref("");
const secretError = ref("");
const secretSaved = ref("");
const generalNotice = ref("");

const workerName = WORKER_NAME;
const d1Database = D1_DATABASE;
const r2Bucket = R2_BUCKET;

const REQUIRED_SECRETS = ["APP_ENCRYPTION_KEY"];

async function apiRequest(path: string, init: RequestInit = {}) {
  const res = await fetch(`${UCORE_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...init.headers },
    ...init,
  });
  if (!res.ok) throw new Error((await res.text()).slice(0, 300));
  return res.json();
}

async function loadSecrets() {
  try {
    const data = await apiRequest("/api/secrets");
    const list: Array<{ key?: string; name?: string; scope?: string; masked?: string; source?: string }> =
      data.secrets || [];
    secrets.value = list.map((s) => ({
      key: s.key || s.name || "unknown",
      source: s.source === "store" ? ("store" as const) : ("env" as const),
      scope: s.scope || "user",
      masked: s.masked || "••••••••",
    }));
  } catch (e) {
    secretError.value = e instanceof Error ? e.message : "Could not load secrets";
  }
}

async function provisionInstance() {
  busy.value = true;
  provisionError.value = "";
  try {
    await apiRequest("/api/system/wrangler/d1/create", {
      method: "POST",
      body: JSON.stringify({ name: D1_DATABASE }),
    });
    await apiRequest("/api/system/wrangler/r2/create", {
      method: "POST",
      body: JSON.stringify({ name: R2_BUCKET }),
    });
    provisioned.value = true;
    generalNotice.value =
      "Cloudflare resources provisioned. Push APP_ENCRYPTION_KEY and any platform credentials to the Worker.";
  } catch (e: any) {
    provisionError.value =
      e?.message ||
      "Provisioning failed. Check that wrangler is authenticated and try again.";
  } finally {
    busy.value = false;
  }
}

async function checkStatus() {
  try {
    const data = await apiRequest("/api/system/wrangler/status");
    provisioned.value = data.provisioned === true;
  } catch {
    provisioned.value = false;
  }
}

async function pushSecret(key: string) {
  const res = await apiRequest(`/api/secrets/${encodeURIComponent(key)}`);
  const value = res.value;
  if (!value) {
    secretError.value = `Secret ${key} has no value in the store`;
    return;
  }
  busy.value = true;
  secretError.value = "";
  try {
    await apiRequest("/api/system/wrangler/secrets/push", {
      method: "POST",
      body: JSON.stringify({ key, value }),
    });
    secretSaved.value = `${key} pushed to Worker`;
  } catch (e: any) {
    secretError.value = e?.message || `Could not push ${key}`;
  } finally {
    busy.value = false;
  }
}

async function pushAllRequired() {
  busy.value = true;
  secretError.value = "";
  try {
    for (const key of REQUIRED_SECRETS) {
      const res = await apiRequest(`/api/secrets/${encodeURIComponent(key)}`);
      if (!res.value) {
        secretError.value = `Required secret ${key} is missing from the store. Add it first.`;
        return;
      }
      await apiRequest("/api/system/wrangler/secrets/push", {
        method: "POST",
        body: JSON.stringify({ key, value: res.value }),
      });
    }
    secretSaved.value = "Required secrets pushed to Worker";
  } catch (e: any) {
    secretError.value = e?.message || "Could not push secrets";
  } finally {
    busy.value = false;
  }
}

async function addSecret(key: string) {
  newSecretKey.value = key;
  document.getElementById("add-secret-name")?.focus();
}

async function saveNewSecret() {
  if (!newSecretKey.value.trim() || !newSecretValue.value.trim() || savingNewSecret.value)
    return;
  savingNewSecret.value = true;
  secretError.value = "";
  try {
    await apiRequest(`/api/secrets/${encodeURIComponent(newSecretKey.value)}`, {
      method: "POST",
      body: JSON.stringify({ value: newSecretValue.value }),
    });
    secretSaved.value = `${newSecretKey.value} saved to uCore secret store`;
    newSecretKey.value = "";
    newSecretValue.value = "";
    await loadSecrets();
  } catch (e: any) {
    secretError.value = e?.message || "Could not save secret";
  } finally {
    savingNewSecret.value = false;
  }
}

watch([() => busy.value, () => savingNewSecret.value], () => {
  if (!busy.value && !savingNewSecret.value) {
    void loadSecrets();
  }
});

onMounted(() => {
  void loadSecrets();
  void checkStatus();
});
</script>

<style scoped>
.social-connect {
  display: grid;
  gap: var(--usx-spacing-lg);
  max-width: 78rem;
  margin-inline: auto;
  padding: 0;
}
.social-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--usx-spacing-sm);
}
.social-heading h2 {
  margin: 0;
  font-size: var(--usx-font-size-lg);
  font-weight: var(--usx-font-weight-semibold);
}
.social-subtitle {
  margin: 0 0 var(--usx-spacing-xs);
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface-muted);
}
.social-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 26rem), 1fr));
  gap: var(--usx-spacing-md);
  min-width: 0;
}
.social-card {
  min-width: 0;
  margin: 0;
  padding: var(--usx-spacing-md);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-lg);
  background: var(--usx-color-surface);
  overflow-wrap: anywhere;
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-md);
}
.social-card-head {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  border: 0;
  padding: 0;
  margin: 0;
  background: transparent;
}
.social-card-title {
  margin: 0;
  font-size: var(--usx-font-size-base);
  font-weight: var(--usx-font-weight-semibold);
  color: var(--usx-color-on-surface);
}
.social-status-list {
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-xs);
  margin: 0;
  padding: 0;
  list-style: none;
}
.social-status-row {
  display: grid;
  grid-template-columns: minmax(0, 8rem) minmax(0, 1fr);
  gap: var(--usx-spacing-sm);
  font-size: var(--usx-font-size-sm);
}
.social-status-row dt {
  color: var(--usx-color-on-surface-muted);
  margin: 0;
}
.social-status-row dd {
  margin: 0;
  overflow-wrap: anywhere;
  font-family: var(--usx-font-family-mono);
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface);
}
.social-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--usx-spacing-sm);
}
.social-actions .usx-btn {
  margin: 0;
}
.social-secret-table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--usx-font-size-sm);
}
.social-secret-table th {
  text-align: left;
  font-weight: var(--usx-font-weight-semibold);
  color: var(--usx-color-on-surface-muted);
  padding: var(--usx-spacing-sm);
  border-bottom: var(--usx-border-width) solid var(--usx-color-border);
  white-space: nowrap;
}
.social-secret-table td {
  padding: var(--usx-spacing-sm);
  border-bottom: var(--usx-border-width) solid var(--usx-color-border);
  vertical-align: middle;
}
.social-secret-key {
  font-family: var(--usx-font-family-mono);
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-primary);
  min-width: 14ch;
}
.social-add-form {
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-sm);
}
.social-add-form label {
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-xs);
  font-size: var(--usx-font-size-sm);
}
.social-add-form .system-var-input {
  padding: var(--usx-spacing-xs) var(--usx-spacing-sm);
  background: var(--usx-color-background);
  border: 1px solid var(--usx-color-border);
  border-radius: var(--usx-radius-sm);
  color: var(--usx-color-on-surface);
  font-size: var(--usx-font-size-sm);
  width: 100%;
  box-sizing: border-box;
}
.system-mono {
  font-family: var(--usx-font-family-mono);
  font-size: var(--usx-font-size-sm);
  overflow-wrap: anywhere;
}
</style>