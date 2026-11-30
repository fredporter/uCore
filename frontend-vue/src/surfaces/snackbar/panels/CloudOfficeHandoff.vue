<template>
  <section v-if="provider" class="surface__panel">
    <h3>{{ provider }} file handoff</h3>
    <p v-if="!configured">Configure the host’s synced folder to exchange files with the Vault.</p>
    <form v-else @submit.prevent="run('intake')">
      <label>Path in synced folder <input v-model.trim="path" placeholder="Projects/Presentation.key" required /></label>
      <button type="submit" class="usx-btn" :disabled="busy || !path"><UIcon name="download" /> Intake to Vault</button>
      <button type="button" class="usx-btn" :disabled="busy || !path" @click="run('publish')"><UIcon name="upload" /> Publish Markdown copy</button>
    </form>
    <p v-if="message" role="status">{{ message }}</p>
    <p v-if="error" role="alert">{{ error }}</p>
  </section>
</template>

<script setup lang="ts">
import { ref, watch } from "vue";
import { useRouter } from "vue-router";
import { UCORE_BASE } from "../../../api/base";
import { useWorkflowStore } from "../../../stores/workflow";
import { useIdentityStore } from "../../../stores/identity";
import UIcon from "../../../skills/atoms/UIcon.vue";

const router = useRouter();
const identity = useIdentityStore();
const workflow = useWorkflowStore();
const provider = ref("");
const configured = ref(false);
const busy = ref(false);
const path = ref("");
const message = ref("");
const error = ref("");
const endpoint = `${UCORE_BASE}/api/editor/office-handoff`;

watch(() => identity.activeProfileId, async (_, __, onCleanup) => {
  const request = new AbortController();
  onCleanup(() => request.abort());
  configured.value = false;
  provider.value = "";
  path.value = "";
  error.value = "";
  message.value = "";
  try {
    const response = await fetch(endpoint, { signal: request.signal });
    if (!response.ok) return;
    const status = await response.json();
    if (request.signal.aborted) return;
    provider.value = status.provider;
    configured.value = status.configured;
  } catch {}
}, { immediate: true });

async function run(action: "intake" | "publish") {
  busy.value = true;
  error.value = "";
  message.value = "";
  const owner = identity.activeProfileId;
  try {
    const response = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path: path.value, action }),
    });
    const result = await response.json();
    if (identity.activeProfileId !== owner) return;
    if (!response.ok) throw new Error(result.error || "File handoff failed");
    if (action === "intake") {
      await workflow.openVaultDocument(result.path, result.path.split("/").at(-1), "");
      await router.push({ path: "/workflow", query: { tab: "editor", file: result.path } });
    } else {
      message.value = `Wrote ${result.companion} to the local synced folder. Check sync status in the host client.`;
    }
  } catch (reason) {
    if (identity.activeProfileId === owner) error.value = reason instanceof Error ? reason.message : "File handoff failed";
  } finally {
    busy.value = false;
  }
}
</script>
