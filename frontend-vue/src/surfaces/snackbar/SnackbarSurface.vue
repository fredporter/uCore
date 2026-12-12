<template>
  <div class="surface" :class="{'surface--tab-nav-vertical':shell.tabOrientation==='vertical'}">
    <SurfaceTabNav :model-value="tab" :tabs="tabs" :orientation="shell.tabOrientation" @update:model-value="router.replace({query:{tab:$event}})" @toggle-orientation="shell.toggleTabOrientation()" />
    <div class="surface__content snackbar-content">
      <template v-if="tab==='dashboard'">
        <header><h2>Snackbar</h2></header>
        <CronovaSupervisor compact />
        <SnackbarMenu />
        <SnackbarKanbanPanel />
        <SnackbarSyncPanel />
        <CloudOfficeHandoff />
        <MacFileMonitor />
        <ThunderbirdIntake />
        <StandardHandoffIntake />
      </template>
      <ClipboardPanel v-else-if="tab==='clipboard'" :quick="route.query.quick === '1'" />
      <SnackbarInstall v-else-if="tab==='install'" />
      <FeedsPanel v-else-if="tab==='feeds'" />
      <template v-else-if="tab==='lists'">
        <RouterLink class="usx-btn" to="/workflow?tab=tasks">Open Lists</RouterLink>
      </template>
      <SnackbarContactsPanel v-else-if="tab==='contacts'" />
      <SnackbarSnacksPanel v-else-if="tab==='snacks'" />
      <SnackbarAppsPanel v-else-if="tab==='apps'" />
      <SnackbarRoutinesPanel v-else-if="tab==='automation'" />
      <SnackbarLogsPanel v-else-if="tab==='logs'" />
      <SnackbarInboxPanel v-else-if="tab==='inbox'" />
    </div>
  </div>
</template>
<script setup lang="ts">
import { computed, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useShellStore } from '../../stores/shell';
import { useSnackbarOpsStore } from '../../stores/snackbarOps';
import SurfaceTabNav from '../../skills/molecules/SurfaceTabNav.vue';
import ClipboardPanel from './panels/ClipboardPanel.vue';
import SnackbarInstall from './panels/SnackbarInstall.vue';
import ThunderbirdIntake from "./panels/ThunderbirdIntake.vue";
import StandardHandoffIntake from "./panels/StandardHandoffIntake.vue";
import MacFileMonitor from "./panels/MacFileMonitor.vue";
import CloudOfficeHandoff from "./panels/CloudOfficeHandoff.vue";
import SnackbarMenu from './panels/SnackbarMenu.vue';
import SnackbarKanbanPanel from './panels/SnackbarKanbanPanel.vue';
import SnackbarSyncPanel from '../../skills/molecules/SnackbarSyncPanel.vue';
import FeedsPanel from '../workflow/panels/FeedsPanel.vue';
import SnackbarContactsPanel from './panels/SnackbarContactsPanel.vue';
import SnackbarSnacksPanel from './panels/SnackbarSnacksPanel.vue';
import SnackbarAppsPanel from './panels/SnackbarAppsPanel.vue';
import SnackbarRoutinesPanel from './panels/SnackbarRoutinesPanel.vue';
import SnackbarLogsPanel from './panels/SnackbarLogsPanel.vue';
import SnackbarInboxPanel from './panels/SnackbarInboxPanel.vue';
import CronovaSupervisor from './panels/CronovaSupervisor.vue';
const shell=useShellStore(),srv=useSnackbarOpsStore(),route=useRoute(),router=useRouter();
const tabs = [
  { id: 'dashboard', label: 'Snackbar', icon: 'storefront' },
  { id: 'lists', label: 'Lists', icon: 'list_alt' },
  { id: 'contacts', label: 'Contacts', icon: 'contacts' },
  { id: 'feeds', label: 'Feeds', icon: 'rss_feed' },
  { id: 'clipboard', label: 'Clipboard', icon: 'content_paste' },
  { id: 'snacks', label: 'Snacks', icon: 'restaurant_menu' },
  { id: 'apps', label: 'Applications', icon: 'apps' },
  { id: 'automation', label: 'Routines', icon: 'auto_mode' },
  { id: 'install', label: 'Install', icon: 'install_desktop' },
  { id: 'inbox', label: 'Inbox', icon: 'inbox' },
];
const tab=computed(()=>tabs.some(t=>t.id===route.query.tab)?String(route.query.tab):route.query.tab==='logs'?'logs':'dashboard');
watch(()=>route.query.tab,value=>{if(['tasks','contacts','notes'].includes(String(value)))void router.replace({path:'/vault',query:{...route.query,tab:undefined,collection:String(value)}});if(value==='services')void router.replace('/server?tab=services');if(value==='skills'||value==='ai')void router.replace({path:'/workflow',query:{...route.query,tab:String(value)}});if(value==='extensions')void router.replace('/snackbar?tab=snacks');},{immediate:true});
watch(tab,value=>{if(value==='snacks')void srv.fetchExecutables();if(value==='logs')void srv.fetchLogs();},{immediate:true});
</script>
<style scoped>
.snackbar-content { padding:var(--usx-spacing-md); }
h2 { font-size:var(--usx-font-size-xl); }
</style>
