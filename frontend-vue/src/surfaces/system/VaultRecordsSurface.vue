<template>
<div class="surface" :class="{ 'surface--tab-nav-vertical': shell.tabOrientation === 'vertical' }">
  <SurfaceTabNav
    :model-value="collectionKind"
    :tabs="collectionTabs"
    :orientation="shell.tabOrientation"
    aria-label="Vault collections"
    @update:model-value="chooseCollection"
  />
  <section class="surface__content vault-records">
    <header><h1>Vault</h1></header>
    <section>
      <div class="app-actions">
        <button class="usx-btn" @click="openVault"><UIcon name="folder_open" aria-hidden="true" />Browse Vault</button>
        <button v-if="route.query.account" class="usx-btn" @click="clearAccount"><UIcon name="collections_bookmark" aria-hidden="true" />All connected records</button>
      </div>
      <ConnectionsPanel
        :key="JSON.stringify([collectionKind, route.query.account, route.query.record])"
        collection-only
        provider-mode="all"
        :initial-kind="collectionKind"
      />
    </section>

<section class="browser-exchange"><h3>Bookmarks and reading lists</h3><p>Import bookmark HTML from Safari, Chrome, Firefox or Edge. Safari exports can include Reading List. This is manual file exchange; your browser owns continuous cloud sync.</p><div class="app-actions"><label for="browser-source">Browser</label><select id="browser-source" v-model="browser"><option value="safari">Safari</option><option value="chrome">Chrome</option><option value="firefox">Firefox</option><option value="edge">Edge</option><option value="browser">Other</option></select><label class="usx-btn" for="browser-export-file"><UIcon name="upload_file" />Import HTML</label><input id="browser-export-file" type="file" accept=".html,.htm,text/html" :disabled="busy" @change="importFile" /><button class="usx-btn" :disabled="busy" @click="exportFile"><UIcon name="download" />Export HTML</button></div><p v-if="message" role="status">{{ message }}</p><p v-if="error" role="alert">{{ error }}</p><div class="app-actions"><button v-for="kind in ['bookmarks','reading_list']" :key="kind" class="usx-btn" :aria-pressed="activeKind===kind" @click="activeKind=kind">{{ kind==='bookmarks'?'Bookmarks / favourites':'Reading list' }} · {{ records.filter(r=>r.kind===kind).length }}</button></div><article v-for="record in records.filter(r=>r.kind===activeKind)" :key="record.id" class="browser-link"><a :href="record.data.url" target="_blank" rel="noopener noreferrer">{{ record.data.title }}</a><small>{{ record.data.folders?.join(' / ') }}</small><label v-if="record.kind==='reading_list'"><input type="checkbox" :checked="record.data.read" @change="markRead(record,($event.target as HTMLInputElement).checked)" />Read locally</label></article></section>
  </section>
</div>
</template>
<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { UCORE_BASE } from '../../api/base';
import UIcon from '../../skills/atoms/UIcon.vue';
import SurfaceTabNav from '../../skills/molecules/SurfaceTabNav.vue';
import { useShellStore } from '../../stores/shell';
import { useVaultPathsStore } from '../../stores/vaultPaths';
import ConnectionsPanel from './ConnectionsPanel.vue';

const records=ref<any[]>([]),activeKind=ref('bookmarks'),browser=ref('safari'),busy=ref(false),error=ref(''),message=ref('');
const route = useRoute();
const router = useRouter();
const shell = useShellStore();
const vaultPaths = useVaultPathsStore();
const collectionTabs = [
  { id: 'tasks', label: 'Tasks', icon: 'checklist' },
  { id: 'contacts', label: 'Contacts', icon: 'contacts' },
  { id: 'notes', label: 'Notes', icon: 'description' },
  { id: 'calendar', label: 'Calendar', icon: 'calendar_month' },
  { id: 'mail', label: 'Mail', icon: 'mail' },
];
const collectionKind = computed(() =>
  collectionTabs.find(tab => tab.id === route.query.collection)?.id ?? 'tasks',
);

function openVault() {
  shell.setSidebarMode('vault');
  shell.setSidebarOpen(true);
}

function clearAccount(){
  const query = {...route.query};
  delete query.account;
  delete query.record;
  void router.replace({query});
}
function chooseCollection(collection: string) {
  if (collection === collectionKind.value) return;
  const query = { ...route.query };
  query.collection = collection;
  delete query.record;
  void router.replace({ query });
}
async function request(path:string,body?:object){const response=await fetch(`${UCORE_BASE}${path}`,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{});if(!response.ok)throw Error((await response.text()).slice(0,240));return response.json();}
async function loadRecords(){const result=await request('/api/connections/records');records.value=result.records.filter((r:any)=>['bookmarks','reading_list'].includes(r.kind));}
async function importFile(event:Event){const input=event.target as HTMLInputElement,file=input.files?.[0];if(!file)return;busy.value=true;error.value='';try{if(file.size>2_000_000)throw Error('Choose an HTML export under 2 MB.');const result=await request('/api/snackbar/sync/browser/import',{html:await file.text(),source:browser.value});await loadRecords();message.value=`${result.imported} added · ${result.updated} updated. No browser settings were changed.`;}catch(e){error.value=e instanceof Error?e.message:'Import unavailable';}finally{busy.value=false;input.value='';}}
async function exportFile(){busy.value=true;try{const response=await fetch(`${UCORE_BASE}/api/snackbar/sync/browser/export`);if(!response.ok)throw Error('Export unavailable');const url=URL.createObjectURL(await response.blob()),link=document.createElement('a');link.href=url;link.download='udos-bookmarks.html';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}catch(e){error.value=e instanceof Error?e.message:'Export unavailable';}finally{busy.value=false;}}
async function markRead(record:any,read:boolean){try{await request('/api/connections/records',{...record,data:{...record.data,read}});await loadRecords();}catch(e){error.value=e instanceof Error?e.message:'Could not save reading state';}}
onMounted(async()=>{
  // Direct /vault entry selects the shared shell browser mode (without
  // opening the sidebar) — Q1 recommendation: Browse Vault / the global
  // toggle still own opening it. Display paths load for any path-naming copy.
  shell.setSidebarMode('vault');
  void vaultPaths.load();
  try{const data=await request('/api/apps');if(data.platform!=='macos')browser.value='firefox';await loadRecords();}catch(e){error.value=e instanceof Error?e.message:'Bookmarks unavailable';}});
</script>
<style scoped>.vault-records{display:grid;gap:20px;text-align:left;padding:16px}.vault-records h2,.vault-records h3,.vault-records h4{margin:0 0 8px}.vault-records p{margin:0 0 12px;color:var(--usx-color-on-surface-muted);font-size:var(--usx-font-size-sm);line-height:1.5}.app-actions{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:8px 0}.usx-btn{display:inline-flex;align-items:center;gap:6px;min-height:32px;padding:4px 8px;margin:0}.vault-records select{height:32px;margin:0;padding:4px 8px;border:1px solid var(--usx-color-border);background:var(--usx-color-surface);color:inherit;border-radius:var(--usx-radius-sm);box-shadow:none}#browser-export-file{position:absolute;width:1px;height:1px;opacity:0}.browser-link small{font-size:var(--usx-font-size-sm);color:var(--usx-color-on-surface-muted)}.browser-link{display:grid;gap:4px;padding:8px 0;border-bottom:1px solid var(--usx-color-border)}.browser-link label{display:flex;align-items:center;gap:8px;margin:0;font-size:var(--usx-font-size-sm)}.browser-link input{margin:0}.vault-records [role=alert]{color:var(--usx-color-danger)}summary{cursor:pointer}</style>
