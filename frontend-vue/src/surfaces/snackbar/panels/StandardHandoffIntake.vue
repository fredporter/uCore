<template>
  <section class="surface__panel">
    <h3>Contacts &amp; calendar file import</h3>
    <p>Import a <code>.vcf</code> or <code>.ics</code> file exported by Evolution, Thunderbird or another local app. Import only — live sync stays with those apps.</p>
    <form @submit.prevent="importFile">
      <label>File <input type="file" accept=".vcf,.ics,text/vcard,text/calendar" @change="selectFile" /></label>
      <button class="usx-btn" type="submit" :disabled="!file || busy">
        <UIcon name="upload_file" /> Import
      </button>
    </form>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="summary" role="status">
      {{ summary }}
      <RouterLink to="/snackbar?tab=feeds">Review in Feeds</RouterLink>
      <RouterLink to="/vault">Open in Vault</RouterLink>
    </p>
  </section>
</template>

<script setup lang="ts">
import { ref } from "vue";
import { UCORE_BASE } from "../../../api/base";
import { useIdentityStore } from "../../../stores/identity";
import UIcon from "../../../skills/atoms/UIcon.vue";

const identity = useIdentityStore();
const busy = ref(false);
const file = ref<File | null>(null);
const summary = ref("");
const error = ref("");

function selectFile(event: Event) {
  file.value = (event.target as HTMLInputElement).files?.[0] || null;
  summary.value = "";
  error.value = "";
}

async function importFile() {
  if (!file.value || busy.value) return;
  const owner = identity.activeProfileId;
  busy.value = true;
  summary.value = "";
  error.value = "";
  try {
    const source = file.value.name.toLowerCase().endsWith(".ics") ? "ics" : "vcf";
    const response = await fetch(
      `${UCORE_BASE}/api/snackbar/sync/standard/import?source=${source}&filename=${encodeURIComponent(file.value.name)}`,
      { method: "POST", body: file.value },
    );
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Import failed");
    if (identity.activeProfileId !== owner) return;
    const kinds = Object.entries(result.kinds || {})
      .map(([kind, count]) => `${count} ${kind}`)
      .join(", ");
    summary.value = `Imported ${result.imported ?? 0} new, updated ${result.updated ?? 0} (${kinds || "no items"}).`;
  } catch (reason) {
    if (identity.activeProfileId === owner) error.value = reason instanceof Error ? reason.message : "Import failed";
  } finally {
    busy.value = false;
  }
}
</script>
