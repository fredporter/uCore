<template><section class="sync-panel"><header><div><h3>Snackbar sync</h3><p>One coordinator for app connections and local exchange.</p></div><button class="usx-btn" @click="router.push('/system?tab=connections')"><UIcon name="apps" />Manage connections</button><button class="usx-btn" :disabled="busy" @click="load"><UIcon name="refresh" />Refresh</button></header><p v-if="error" role="alert">{{ error }}</p><p v-if="!connections.length">No app connections configured. Local tasks and notes remain available.</p><article v-for="item in connections" :key="item.id"><div><strong>{{ item.health.account || (item.provider==='apple'?'Local Mac apps':'Google Apps connector') }}</strong><small>{{ cadenceLabel(item) }} · {{ item.health.state?.replaceAll('_',' ') }}</small><small v-if="item.health.error">{{ item.health.error }}</small><small v-if="planText(item)">{{ planText(item) }}</small><small v-if="item.health.last_success">Last successful sync {{ new Date(item.health.last_success).toLocaleString() }} · {{ item.health.pulled || 0 }} new · {{ item.health.updated || 0 }} updated · {{ item.health.pushed || 0 }} pushed</small><small v-if="item.health.conflicts">{{ item.health.conflicts }} changes need review</small><small v-if="pendingCount(item.id)">{{ pendingCount(item.id) }} interrupted export(s) need review</small><small v-if="limitationText(item)">{{ limitationText(item) }}</small></div><button class="usx-btn" :disabled="busy" @click="run(item.id)"><UIcon name="sync" />Sync now</button></article><p v-if="conflictsTotal">Changes need review: {{ conflictsTotal }}</p><p v-if="message" role="status">{{ message }}</p></section></template>
<script setup lang="ts">
import { computed,onMounted,ref } from 'vue';import { useRouter } from 'vue-router';import { UCORE_BASE } from '../../api/base';import UIcon from '../atoms/UIcon.vue';
const router=useRouter(),connections=ref<any[]>([]),plans=ref<Record<string,any>>({}),capabilities=ref<Record<string,any>>({}),conflictsTotal=ref(0),pendingTotal=ref(0),busy=ref(false),error=ref(''),message=ref('');
async function api(body?:object){const response=await fetch(`${UCORE_BASE}/api/snackbar/sync`,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{});if(!response.ok)throw Error((await response.text()).slice(0,200));return response.json();}
function cadenceLabel(item:any):string{
  if(item.provider==='google')return 'Manual only — Advanced direct cloud';
  if(item.provider==='apple'&&item.config?.enabled)return `Scheduled local intake · every ${item.config.interval||300}s`;
  return 'Manual only';
}
function planText(item:any):string{
  const plan=plans.value[item.id];if(!plan)return '';
  const parts=Object.entries(plan).map(([kind,p]:[string,any])=>{
    const lists=p.lists?.length===1?'1 list':`${p.lists?.length||0} lists`;
    const records=p.selection==='records'?`${p.records_selected||0} chosen records`:'all matching';
    const base=`${kind}: ${p.direction==='both'?'push and pull':'pull'} ${lists} · ${records}`;
    return p.direction==='both'?`${base} · ${p.outbound||0} to write`:base;
  });
  return parts.length?`Plan — ${parts.join(' · ')}`:'';
}
function pendingCount(cid:string):number{return pendingExports.value.filter((p:any)=>p.connection===cid).length;}
const pendingExports=ref<any[]>([]);
function limitationText(item:any):string{
  const caps=capabilities.value[item.provider];if(!caps)return '';
  const texts=Object.entries(caps.collections||{})
    .filter(([,c]:[string,any])=>c?.limitations)
    .map(([kind,c]:[string,any])=>`${kind}: ${c.limitations}`);
  return texts.length?texts.join(' '):'';
}
async function load(){busy.value=true;try{const data=await api();connections.value=data.connections||[];plans.value=data.plans||{};capabilities.value=data.capabilities||{};conflictsTotal.value=typeof data.conflicts==='number'?data.conflicts:0;pendingExports.value=Array.isArray(data.pending_exports)?data.pending_exports:[];pendingTotal.value=pendingExports.value.length;error.value='';}catch(e){error.value=e instanceof Error?e.message:'Sync status unavailable';}finally{busy.value=false;}}
async function run(connection:string){busy.value=true;error.value='';try{const result=await api({connection});message.value=result.error||`Sync: ${result.state}`;await load();}catch(e){error.value=e instanceof Error?e.message:'Sync unavailable';}finally{busy.value=false;}}
onMounted(load);
</script>
<style scoped>.sync-panel{text-align:left;padding:16px;border:1px solid var(--usx-color-border);border-radius:var(--usx-radius-sm);}.sync-panel header{display:flex;align-items:center;gap:8px;flex-wrap:wrap}.sync-panel header>div{flex:1;min-width:12rem}.sync-panel h3,.sync-panel p{margin:0 0 8px}.sync-panel p,small{font-size:var(--usx-font-size-sm);color:var(--usx-color-on-surface-muted)}article{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:8px 0;border-top:1px solid var(--usx-color-border)}article div{display:grid;gap:4px}.usx-btn{display:inline-flex;align-items:center;gap:6px;margin:0;min-height:32px;padding:4px 8px}.sync-panel [role=alert]{color:var(--usx-color-danger)}</style>
