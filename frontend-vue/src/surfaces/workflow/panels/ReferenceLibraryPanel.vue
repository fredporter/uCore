<script setup lang="ts">
import { ref, watch } from "vue";
import { useRoute } from "vue-router";
import UIcon from "@/skills/atoms/UIcon.vue";

const kinds: Record<string, string> = {
  binder_source: "Source",
  edition_output: "Edition",
  publication: "Publication",
  nugget: "Nugget",
};
interface Reference {
  reference_id: string;
  title: string;
  path: string;
  binder_id: string;
  kind: string;
  state: string;
  extract: string;
}
interface Resolution {
  state: string;
  verified: boolean;
  revision?: string;
  payload_sha256?: string;
  preview?: string;
  preview_truncated?: boolean;
}
type State = "loading" | "ready" | "unavailable" | "error";
class Unavailable extends Error {}

async function request<T>(path: string, params: Record<string, string>, signal: AbortSignal) {
  const response = await fetch(`${path}?${new URLSearchParams(params)}`, {
    signal: AbortSignal.any([signal, AbortSignal.timeout(10000)]),
    headers: { Accept: "application/json" },
  });
  if ([404, 502, 503, 504].includes(response.status)) throw new Unavailable();
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return await response.json() as T;
}

const route = useRoute();
const query = ref("");
const binder = ref(typeof route.query.binder === "string" ? route.query.binder : "");
const kind = ref("");
const binders = ref<{ id: string; title: string }[]>([]);
const rows = ref<Reference[]>([]);
const state = ref<State>("loading");
const selected = ref<Reference>();
const resolution = ref<Resolution>();
const detailState = ref<State>("loading");
const refresh = ref(0);
const reopen = ref(0);

watch(refresh, async (_, __, onCleanup) => {
  const controller = new AbortController();
  onCleanup(() => controller.abort());
  try {
    const data = await request<{ binders: { id?: string; name?: string; title?: string }[] }>(
      "/api/binder/list", {}, controller.signal,
    );
    if (!controller.signal.aborted) {
      binders.value = data.binders.flatMap(item => {
        const id = item.id || item.name;
        return id ? [{ id, title: item.title || id }] : [];
      });
    }
  } catch {
    // The catalogue remains searchable while the independent Binder list is unavailable.
  }
}, { immediate: true });

watch([query, binder, kind, refresh], (_, __, onCleanup) => {
  const controller = new AbortController();
  state.value = "loading";
  selected.value = undefined;
  const timer = window.setTimeout(async () => {
    try {
      const found = await request<{ results: Reference[] }>("/api/library/references/search", {
        q: query.value.trim(), binder: binder.value, kind: kind.value, limit: "50",
      }, controller.signal);
      if (controller.signal.aborted) return;
      if (!Array.isArray(found.results)) throw new Error("Invalid catalogue response");
      rows.value = found.results;
      state.value = "ready";
    } catch (error) {
      if (!controller.signal.aborted) state.value = error instanceof Unavailable ? "unavailable" : "error";
    }
  }, 180);
  onCleanup(() => {
    window.clearTimeout(timer);
    controller.abort();
  });
}, { immediate: true });

watch([selected, reopen], async ([entry], _, onCleanup) => {
  if (!entry) return;
  const controller = new AbortController();
  onCleanup(() => controller.abort());
  detailState.value = "loading";
  resolution.value = undefined;
  try {
    const result = await request<Resolution>("/api/library/references/resolve", {
      id: entry.reference_id, preview: "1",
    }, controller.signal);
    if (controller.signal.aborted) return;
    resolution.value = result;
    detailState.value = result.verified && ["pinned", "revised"].includes(result.state)
      ? "ready" : "unavailable";
  } catch (error) {
    if (!controller.signal.aborted) detailState.value = error instanceof Unavailable ? "unavailable" : "error";
  }
});

function referenceKind(entry: Reference) {
  if (entry.kind !== "binder_source") return kinds[entry.kind] || entry.kind;
  const edition = /^edition-source:(\d+):/.exec(entry.reference_id);
  return edition ? `Edition ${edition[1]} source` : "Binder source";
}

function referenceTitle(entry: Reference) {
  const segments = entry.path.split("/");
  const filename = segments.pop();
  if (entry.kind === "binder_source" && filename) {
    return entry.reference_id.endsWith(":normalized")
      ? `${segments.pop() || filename} · normalized` : filename;
  }
  return entry.title || entry.reference_id;
}

function binderTitle(id: string) {
  return binders.value.find(item => item.id === id)?.title || id || "Vault history";
}
</script>

<template>
  <article class="reference-library">
    <header class="library-header">
      <div>
        <RouterLink class="back-link" :to="{ path: '/workflow', query: { tab: 'binder', binder: binder || undefined } }">
          <UIcon name="arrow_back" aria-hidden="true" /> Binders
        </RouterLink>
        <h1>Library &amp; Binders</h1>
        <p>Search archived sources and open the revision recorded in each reference.</p>
      </div>
    </header>

    <div class="filters" role="search" aria-label="Search references">
      <label for="reference-query">Search references
        <input id="reference-query" v-model="query" type="search" placeholder="Search titles, citations and extracts" />
      </label>
      <label for="reference-binder">Binder
        <select id="reference-binder" v-model="binder">
          <option value="">All binders</option>
          <option v-if="binder && !binders.some(item => item.id === binder)" :value="binder">{{ binder }}</option>
          <option v-for="item in binders" :key="item.id" :value="item.id">{{ item.title }}</option>
        </select>
      </label>
      <label for="reference-kind">Reference type
        <select id="reference-kind" v-model="kind">
          <option value="">All types</option>
          <option v-for="(label, value) in kinds" :key="value" :value="value">{{ label }}</option>
        </select>
      </label>
    </div>

    <div class="library-grid">
      <section class="results" aria-label="Reference results" :aria-busy="state === 'loading'">
        <div class="results-header">
          <h2>References</h2>
          <span v-if="state === 'ready'" role="status">{{ rows.length === 50 ? 'First 50 results' : `${rows.length} results` }}</span>
        </div>
        <p v-if="state === 'loading'" class="message" role="status">Loading references…</p>
        <div v-else-if="state !== 'ready'" class="message" role="alert">
          <strong>{{ state === 'unavailable' ? 'Reference catalogue unavailable' : 'Could not load references' }}</strong>
          <p>{{ state === 'unavailable' ? 'The backend could not serve the catalogue.' : 'The request failed. You can retry with the same filters.' }}</p>
          <button class="usx-btn" type="button" @click="refresh++">Retry search</button>
        </div>
        <div v-else-if="!rows.length" class="message">
          <strong>No references found</strong>
          <p>Try a different search or clear the filters.</p>
        </div>
        <ul v-else>
          <li v-for="entry in rows" :key="entry.reference_id">
            <button class="reference-row" type="button" :aria-pressed="selected?.reference_id === entry.reference_id" @click="selected = entry">
              <UIcon :name="entry.kind === 'binder_source' ? 'description' : 'book'" aria-hidden="true" />
              <span class="row-label">
                <strong>{{ referenceTitle(entry) }}</strong>
                <small>{{ binderTitle(entry.binder_id) }} · {{ referenceKind(entry) }}</small>
              </span>
              <span class="pin-state" :data-state="entry.state">{{ entry.state }}</span>
            </button>
          </li>
        </ul>
      </section>

      <section class="reader" aria-label="Reference reader" :aria-busy="Boolean(selected && detailState === 'loading')">
        <h2>{{ selected ? referenceTitle(selected) : 'Reference reader' }}</h2>
        <p v-if="!selected">Select a reference to verify and open its pinned revision.</p>
        <p v-else-if="detailState === 'loading'" role="status">Opening pinned revision…</p>
        <div v-else-if="detailState !== 'ready'" role="alert">
          <h3>{{ detailState === 'unavailable' ? 'Pinned revision unavailable' : 'Could not open reference' }}</h3>
          <p>{{ detailState === 'unavailable' ? 'The stored revision could not be verified or is missing.' : 'The verification request failed.' }}</p>
          <button class="usx-btn" type="button" @click="reopen++">Retry opening</button>
        </div>
        <template v-else-if="resolution">
          <p class="verified"><UIcon name="verified" aria-hidden="true" /> Verified pinned revision</p>
          <p v-if="resolution.state === 'revised'">A newer revision exists. This reader shows the recorded revision.</p>
          <template v-if="resolution.preview !== undefined">
            <h3>Pinned content</h3>
            <pre>{{ resolution.preview || '(Empty file)' }}</pre>
            <p v-if="resolution.preview_truncated">Showing the first 16 KiB of the pinned content.</p>
          </template>
          <template v-else>
            <p>A text preview is unavailable for this reference.</p>
            <blockquote v-if="selected.extract">{{ selected.extract }}</blockquote>
          </template>
          <dl>
            <dt>Revision</dt><dd>{{ resolution.revision }}</dd>
            <dt>SHA-256</dt><dd>{{ resolution.payload_sha256 }}</dd>
          </dl>
        </template>
      </section>
    </div>
  </article>
</template>

<style scoped>
.reference-library { --line: var(--pico-muted-border-color, #cdd5df); --muted: var(--pico-muted-color, #536073); --paper: var(--pico-card-background-color, #fff); --accent: var(--pico-primary, #1769a3); width: min(1180px, 100%); margin-inline: auto; padding: clamp(1rem, 4vw, 3rem); box-sizing: border-box; }
.library-header { margin-bottom: 1.75rem; }
.back-link, .verified { display: inline-flex; align-items: center; gap: .35rem; }
.library-header h1 { margin: .65rem 0 .2rem; font-size: clamp(1.75rem, 4vw, 2.6rem); }
p, small { color: var(--muted); }
.filters { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 1fr) minmax(0, 1fr); gap: 1rem; margin-bottom: 1.25rem; border: 0; box-shadow: none; }
.filters label { font-weight: 600; font-size: .9rem; }
.filters :is(input, select) { margin: .35rem 0 0; font-size: .95rem; }
.library-grid { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 1.25rem; align-items: start; }
.results, .reader { background: var(--paper); border: 1px solid var(--line); border-radius: .75rem; overflow: hidden; }
.results-header { display: flex; align-items: baseline; justify-content: space-between; gap: 1rem; padding: 1rem 1.25rem; border-bottom: 1px solid var(--line); }
h2 { font-size: 1.2rem; margin: 0; }
h3 { font-size: 1rem; }
.results-header span { color: var(--muted); font-size: .85rem; }
ul, li { list-style: none; margin: 0; padding: 0; }
li + li { border-top: 1px solid var(--line); }
.reference-row { display: flex; width: 100%; align-items: center; gap: .75rem; margin: 0; padding: .8rem 1.2rem; border: 0; border-radius: 0; color: inherit; background: transparent; text-align: left; }
.reference-row:hover, .reference-row[aria-pressed="true"] { background: color-mix(in srgb, var(--accent) 11%, var(--paper)); }
.reference-row[aria-pressed="true"] { box-shadow: inset 3px 0 var(--accent); }
.reference-row:focus-visible { outline: 2px solid var(--accent); outline-offset: -3px; }
.row-label { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.row-label small { display: block; margin-top: .15rem; }
.pin-state { font-size: .72rem; border: 1px solid var(--line); padding: .18rem .48rem; border-radius: 1rem; text-transform: capitalize; }
.pin-state[data-state="pinned"], .verified { color: var(--accent); }
.message, .reader { padding: 1.25rem; }
.reader > p { margin: .75rem 0 1rem; }
.reader h3 { margin: 1rem 0 .5rem; }
.reader pre { margin: 0; }
pre { white-space: pre-wrap; overflow-wrap: anywhere; max-height: 22rem; overflow: auto; padding: .9rem; font-size: .82rem; border: 1px solid var(--line); border-radius: .4rem; }
dl { margin: 1.25rem 0 0; font-size: .82rem; }
dt { color: var(--muted); }
dd { margin: 0 0 .6rem; overflow-wrap: anywhere; font-family: monospace; }
@media (max-width: 700px) {
  .library-grid { grid-template-columns: 1fr; }
  .filters { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .filters label:first-child { grid-column: 1 / -1; }
}
</style>
