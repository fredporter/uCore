<template>
  <section class="surface__panel" :aria-label="filename">
    <strong>{{ filename }}</strong>
    <p v-if="editor === 'presentation'">Import slide text into an editable Marp document.</p>
    <button v-if="editor === 'presentation'" class="usx-btn" type="button" :disabled="busy" @click="run('import')">
      <UIcon name="upload_file" /> Import to Marp
    </button>
    <button v-if="!url" class="usx-btn" type="button" :disabled="busy" @click="run('external')">
      <UIcon name="open_in_new" /> Get {{ label }} link
    </button>
    <a v-else class="usx-btn" :href="url" target="_blank" rel="noopener noreferrer">
      <UIcon name="open_in_new" /> Open in {{ label }}
    </a>
    <p v-if="!shortcut">Open or import the source in {{ label }} using your synced folder or a downloaded copy.</p>
    <a v-if="!shortcut" class="usx-btn" :href="downloadUrl"><UIcon name="download" /> Download source</a>
    <RouterLink v-if="error" to="/system?tab=identity">Google account in Profiles</RouterLink>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="busy" role="status">Preparing file…</p>
  </section>
</template>

<script setup lang="ts">
import { computed, ref } from "vue";
import { UCORE_BASE } from "../../../api/base";
import UIcon from "../../atoms/UIcon.vue";

const props = defineProps<{ path: string; filename: string; editor: "document" | "spreadsheets" | "presentation" }>();
const emit = defineEmits<{ imported: [file: { path: string; name: string }] }>();
const shortcut = computed(() => /\.(?:gdoc|gsheet|gslides|sheets|slides)$/i.test(props.filename));
const downloadUrl = computed(() => `${UCORE_BASE}/api/editor/office/download?path=${encodeURIComponent(props.path)}`);
const busy = ref(false);
const url = ref("");
const error = ref("");
const label = computed(() => ({ document: "Google Docs", spreadsheets: "Google Sheets", presentation: "Google Slides" })[props.editor]);

async function run(action: "import" | "external") {
  busy.value = true;
  error.value = "";
  try {
    const response = await fetch(`${UCORE_BASE}/api/editor/office`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path: props.path, action }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Could not prepare this file");
    if (action === "import") emit("imported", result);
    else {
      const destination = new URL(result.url);
      if (destination.origin !== "https://docs.google.com") throw new Error("Unexpected editor URL");
      url.value = destination.href;
    }
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : "Could not prepare this file";
  } finally {
    busy.value = false;
  }
}
</script>
