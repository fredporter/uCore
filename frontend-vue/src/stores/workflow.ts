/**
 * @module stores/workflow
 * @description Workflow surface state — tasks, missions, binder, publish, kanban.
 * Wires to backend /api/workflows/*, /api/system/workflow, /api/workflow/tasks,
 * and /api/knowledge/adapter/mission-task-binder endpoints.
 */
import { defineStore } from "pinia";
import { useWorkspaceStore } from "./workspace";
import { ref, computed } from "vue";
import {
  ensureCapabilityReady,
  type CapabilityPreflightResult,
} from "@/api/preflight";
import { getEditorSurface } from "@/composables/useEditorSurface";

export type WorkflowTab =
  | "mission-control"
  | "tasks"
  | "binder"
  | "contacts"
  | "notes"
  | "feeds"
  | "queue"
  | "skills"
  | "ai"
  | "research"
  | "editor"
  | "automation";

export interface WorkflowTask {
  id: string;
  title: string;
  status: string;
  priority: "low" | "medium" | "high";
  board: string;
  tags: string[];
  description: string;
  binder?: string;
  mission?: string;
  group?: string;
  workspace?: string;
  workflowType?: "user" | "developer" | "system" | "autonomous";
  summary?: string;
  notes?: string;
  assetPaths?: string[];
  steps?: WorkflowStep[];
  completedAt?: string | null;
  action_type?: string;
  action_payload?: Record<string, any>;
  approval_status?: string;
  due?: string;
}

export type WorkflowStepStatus =
  | "todo"
  | "in-progress"
  | "completed"
  | "blocked";

export interface WorkflowStep {
  id: string;
  title: string;
  status: WorkflowStepStatus;
  notes?: string;
  summary?: string;
  assetPaths?: string[];
}

export interface WorkflowEvidenceRecord {
  ts: string;
  kind: string;
  actor: string;
  title: string;
  detail?: string;
  refs?: string[];
  capabilities?: string[];
  model?: string;
  cost?: number;
}

export interface DelegationResult {
  run_id: string;
  task_id: string;
  provider: string;
  model: string;
  content: string;
  refs: string[];
  context: { notes: number; characters: number; retrieval: string | null; truncated: boolean };
}

interface WorkflowTaskPatch {
  mission?: string;
  status?: string;
  priority?: "low" | "medium" | "high";
  board?: string;
  title?: string;
  tags?: string[];
  body?: string;
  binder?: string;
  group?: string;
}

export interface WorkflowFile {
  id: string;
  path: string;
  filename: string;
  extension: string;
  binder: string;
  content: string;
  readOnly: boolean;
  binderId?: string;
  baseHash?: string;
  version?: string;
}

export interface Mission {
  id: string;
  title: string;
  status: string;
  priority: string;
  description: string;
  taskIds: string[];
  binder?: string;
}

export interface MissionTaskBinderRow {
  workspace_id: string;
  mission: string;
  task: string;
  binder: string;
  title: string;
}

export interface WorkflowDefinition {
  id: string;
  name: string;
  description: string;
  schedule: string;
  steps: Array<{
    type: string;
    skill_id: string;
    params: Record<string, unknown>;
  }>;
  created_at: string;
  updated_at: string;
}

export interface WorkflowScheduleOccurrence {
  occurrence_id: string;
  schedule_id: string;
  revision: number;
  due_at: string;
  status: string;
  run_id: string | null;
  reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface WorkflowSchedule {
  schedule_id: string;
  workflow_id: string;
  kind: string;
  revision: number;
  timezone: string;
  local_time: string;
  delay_seconds: number;
  enabled: boolean;
  planned: boolean;
  occurrences: WorkflowScheduleOccurrence[];
}

export interface WorkflowRun {
  run_id: string;
  workflow_id: string;
  workflow_name: string;
  started_at: string;
  finished_at: string;
  status: string;
  mission_id?: string | null;
  steps: Array<{
    index: number;
    type: string;
    skill_id: string;
    success: boolean;
    result?: Record<string, unknown>;
    error?: string;
  }>;
}

/** One read-only receipt from GET /api/queue (A07/C07 unified Queue). */
export type QueueBucket = "queued" | "executing" | "needs_attention" | "completed" | "cancelled" | "blocked";

export interface QueueReceipt {
  kind: "workflow" | "research" | "model-download" | "app" | "sync" | "roundtable";
  source_id: string;
  mission_id: string | null;
  title: string;
  raw_state: string;
  bucket: QueueBucket;
  progress_pct: number | null;
  error: string | null;
  attempts: number | null;
  retry_safe: boolean;
  auto_retry: boolean;
  next_retry_at: string | null;
  result_ref: Record<string, unknown> | null;
  created_at: string | null;
  started_at: string | null;
  updated_at: string | null;
  completed_at: string | null;
  detail_url: string | null;
}

export interface WorkflowStatus {
  domain?: string;
  source_of_truth?: string;
  next_actions?: string[];
  tasker?: {
    boards: Array<{ name: string; count: number; path: string }>;
    total_tasks: number;
  };
  vault?: {
    ready: boolean;
    missing_layers: string[];
  };
  maintenance?: {
    scheduler_status: string;
    next_run: string;
  };
}

export const WORKFLOW_TABS: { id: WorkflowTab; label: string; icon: string }[] =
  [
    { id: "mission-control", label: "Mission Control", icon: "schedule" },
    { id: "tasks", label: "Task List", icon: "list_alt" },
    { id: "binder", label: "Binders", icon: "book" },
    { id: "research", label: "Research", icon: "search" },
    { id: "queue", label: "Queue", icon: "pending_actions" },
    { id: "editor", label: "Editor", icon: "diamond" },
    { id: "ai", label: "Assistant", icon: "chat" },
    { id: "skills", label: "Skills", icon: "extension" },
    { id: "automation", label: "Automation", icon: "auto_mode" },
  ];

import { SNACKBAR_BASE } from "@/api/base";

const API = SNACKBAR_BASE;

function normalizeWorkflowTask(task: WorkflowTask): WorkflowTask {
  const steps = task.steps?.length
    ? task.steps.map((step, index) => ({
        id: step.id || `${task.id}:step-${index + 1}`,
        title: step.title || `Step ${index + 1}`,
        status: step.status || "todo",
        notes: step.notes || "",
        summary: step.summary || "",
        assetPaths: Array.isArray(step.assetPaths) ? step.assetPaths : [],
      }))
    : [];

  return {
    ...task,
    binder: task.binder || "",
    workspace: task.workspace || "User Vault",
    workflowType: task.workflowType || "user",
    summary: task.summary ?? task.description ?? "",
    notes: task.notes ?? "",
    assetPaths: Array.isArray(task.assetPaths) ? task.assetPaths : [],
    steps,
    completedAt: task.completedAt ?? null,
  };
}

function deriveTaskStatusFromSteps(steps: WorkflowStep[]): string {
  if (steps.length === 0) return "todo";
  if (steps.some((step) => step.status === "blocked")) return "blocked";
  if (steps.every((step) => step.status === "completed")) return "completed";
  if (steps.some((step) => step.status === "in-progress")) return "in-progress";
  return "todo";
}

function nextStepStatus(status: WorkflowStepStatus): WorkflowStepStatus {
  if (status === "todo") return "in-progress";
  if (status === "in-progress") return "completed";
  if (status === "completed") return "todo";
  return "todo";
}

const DEFAULT_EDITOR_FILE: WorkflowFile = {
  id: "system:welcome-ucode",
  path: "virtual/Welcome to uCode.md",
  filename: "Welcome to uCode.md",
  extension: "md",
  binder: "",
  content: `# Welcome to uCode

Start writing in the Markdown editor right away.

## Quick start

- Use the left sidebar to open files from your vault.
- Switch edit mode between Prose and Code in the editor toolbar.
- Changes here are local until you save/publish through your workflow lane.
`,
  readOnly: false,
};

export const useWorkflowStore = defineStore("workflow", () => {
  const EDITOR_MODE_KEY = "ucore.workflow.editor-mode";
  const editorSurface = getEditorSurface();

  function readEditorMode(): "prose" | "code" {
    try {
      const saved = localStorage.getItem(EDITOR_MODE_KEY);
      return saved === "code" ? "code" : "prose";
    } catch {
      return "prose";
    }
  }

  const activeTab = ref<WorkflowTab>("tasks");
  const activeList = ref("");
  const listNames = ref<string[]>([]);
  const activeBinderId = ref("");
  const binderStage = ref("brief");
  const binderCreateRequested = ref(false);
  const binders = ref<Array<{
    id: string;
    title?: string;
    name?: string;
    state?: string;
    /** Materials returned by `GET /api/binder/list`; a rename must not drop them. */
    documents?: Array<{ filename: string; path?: string }>;
    requirements?: Array<Record<string, unknown>>;
    sources?: Array<Record<string, unknown>>;
  }>>([]);
  const trashedBinderIds = ref<string[]>([]);
  const binderDocument = ref<WorkflowFile | null>(null);
  const editorDrafts = ref<Record<string, string>>({});
  const editorBaseHashes = ref<Record<string, string>>({});
  const tasks = ref<WorkflowTask[]>([]);
  const missions = ref<Mission[]>([]);
  const activeMissionId = ref("");
  const missionTasks = computed(() => activeMissionId.value ? tasks.value.filter(task => task.mission === activeMissionId.value) : tasks.value);
  const selectedTask = ref<WorkflowTask | null>(null);
  const selectedFile = ref<WorkflowFile | null>(null);
  const editorOpen = ref(false);
  // Note: side-by-side editor (showEditorPane, paneLayout) deprecated in favor of Markdown WYSIWYG
  const editorMode = ref<"prose" | "code">(readEditorMode());

  // Backend-fetched state
  const loading = ref(false);
  const error = ref<string | null>(null);
  const taskError = ref<string | null>(null);
  const workflowStatus = ref<WorkflowStatus | null>(null);
  const missionTaskBinderRows = ref<MissionTaskBinderRow[]>([]);
  const workflowDefinitions = ref<WorkflowDefinition[]>([]);
  const workflowRuns = ref<WorkflowRun[]>([]);
  const queueReceipts = ref<QueueReceipt[]>([]);
  const schedules = ref<WorkflowSchedule[]>([]);
  const capabilityRepairs = ref<Record<string, CapabilityPreflightResult>>({});

  const taskLists = computed(() => [...new Set([...listNames.value, ...tasks.value.map(task => task.board), activeList.value])].filter(Boolean).sort());
  const scopedTasks = computed(() => missionTasks.value.filter(task =>
    (activeBinderId.value || !activeList.value || task.board === activeList.value) &&
    (!activeBinderId.value || task.binder === activeBinderId.value),
  ));
  const orderedContextTasks = computed(() => [...scopedTasks.value].sort((a, b) => {
    const ranks: Record<string, number> = { "in-progress": 0, todo: 1, blocked: 2, review: 3, completed: 4 };
    return (ranks[a.status] ?? 5) - (ranks[b.status] ?? 5) || a.title.localeCompare(b.title);
  }));
  const binderChoices = computed(() => [...new Set([...binders.value.map(binder => binder.id), ...tasks.value.map(task => task.binder || "")])].filter(id => id && !trashedBinderIds.value.includes(id)).map(id => ({ id, title: binders.value.find(binder => binder.id === id)?.title || id, hasContent: binders.value.some(binder => binder.id === id) })));
  const relatedTasks = computed(() => selectedTask.value
    ? orderedContextTasks.value.filter(task => (task.group || "") === (selectedTask.value?.group || ""))
    : orderedContextTasks.value);
  const locationLabel = computed(() => (activeTab.value === "editor" && !selectedTask.value && !binderDocument.value && editorSurface.currentFile.value) ? editorSurface.currentFile.value.path : [
    activeBinderId.value ? (binders.value.find(binder => binder.id === activeBinderId.value)?.title || activeBinderId.value) : "",
    activeList.value,
    activeTab.value === "editor" ? selectedTask.value?.group : "",
  ].filter(Boolean).join(" / ") || "All tasks");
  const editorKey = computed(() => selectedTask.value ? `task:${selectedTask.value.id}` : editorSurface.currentFile.value?.path || selectedFile.value?.path || "");
  const hasEditorDraft = computed(() => Object.hasOwn(editorDrafts.value, editorKey.value));

  // Legacy list links may name a known Binder. Provider boards remain metadata.
  function setTaskContext(board = "", binder = "", resolveLegacyList = true) {
    const requestedBinder = binder || (resolveLegacyList && binders.value.some(item => item.id === board) ? board : "");
    const resolvedBinder = trashedBinderIds.value.includes(requestedBinder) ? "" : requestedBinder;
    activeBinderId.value = resolvedBinder;
    activeList.value = resolvedBinder ? "" : board;
  }
  function showList(board = "", binder = "") {
    setTaskContext(board, binder);
    activeTab.value = "tasks";
  }
  function selectMission(id: string) {
    activeMissionId.value = id;
    const mission = missions.value.find(item => item.id === id);
    setTaskContext("", mission?.binder || "");
  }
  async function fetchMissions() {
    const response = await fetch(`${API}/api/workflow/missions`, { signal: AbortSignal.timeout(8000) });
    if (!response.ok) throw new Error("Could not load missions");
    const data = await response.json();
    missions.value = (data.missions || []).map((mission: any) => ({ ...mission, description: mission.title, priority: 'medium', taskIds: tasks.value.filter(task => task.mission === mission.id).map(task => task.id) }));
  }
  async function createMission(title: string, binder?: string) {
    const response = await fetch(`${API}/api/workflow/missions`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ title, binder }), signal: AbortSignal.timeout(8000) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Could not create mission");
    await fetchMissions();
    selectMission(data.mission.id);
  }
  async function updateMission(id: string, patch: { status?: string; binder?: string }) {
    const response = await fetch(`${API}/api/workflow/missions/${encodeURIComponent(id)}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(patch), signal: AbortSignal.timeout(8000) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Could not update mission");
    await fetchMissions();
  }
  function showBinder(id: string) {
    activeBinderId.value = id;
    activeList.value = "";
    setTab("binder");
  }
  function requestBinderCreation() {
    setTab("mission-control");
  }
  function openTask(task: WorkflowTask) {
    activeMissionId.value = task.mission || "";
    selectTask(task);
    setTaskContext(task.board, task.binder || "", false);
    activeTab.value = "editor";
  }
  async function fetchLists() {
    const response = await fetch(`${API}/api/workflow/lists`, { signal: AbortSignal.timeout(8000) });
    if (!response.ok) throw new Error("Could not load task lists");
    const data = await response.json();
    listNames.value = (data.boards || []).map((board: { name: string }) => board.name);
  }
  async function createList(name: string) {
    const response = await fetch(`${API}/api/workflow/lists`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name }), signal: AbortSignal.timeout(8000) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Could not create list");
    await fetchLists();
    showList(data.name);
  }
  let binderFetch: Promise<void> | null = null;
  async function fetchBinders(force = false): Promise<void> {
    if (binderFetch) { await binderFetch; if (!force) return; }
    const work = (async () => {
      const response = await fetch(`${API}/api/binder/list`, { signal: AbortSignal.timeout(8000) });
      if (!response.ok) throw new Error("Could not load binders");
      const data = await response.json();
      binders.value = (data.binders || []).map((binder: any) => ({ ...binder, id: binder.id || binder.name }));
      trashedBinderIds.value = data.trashed_ids || [];
    })();
    binderFetch = work;
    try { await work; } finally { if (binderFetch === work) binderFetch = null; }
  }
  async function mutateBinder(id: string, method: "PATCH" | "DELETE", title?: string) {
    const operation = method === "PATCH" ? "rename" : "delete";
    const response = await fetch(`${API}/api/binder/${encodeURIComponent(id)}${method === "PATCH" ? "/title" : ""}`, {
      method,
      ...(title === undefined ? {} : {
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title }),
      }),
      signal: AbortSignal.timeout(8000),
    });
    const data = await response.json().catch(() => null);
    if (!response.ok || !data?.success) {
      throw new Error(data?.error || `Could not ${operation} Binder (HTTP ${response.status})`);
    }
    await binderFetch?.catch(() => {});
    return data;
  }
  async function renameBinder(id: string, title: string) {
    const data = await mutateBinder(id, "PATCH", title.trim());
    const binder = binders.value.find(item => item.id === id);
    if (binder) binder.title = data.binder.title;
  }
  async function deleteBinder(id: string) {
    await mutateBinder(id, "DELETE");
    binders.value = binders.value.filter(binder => binder.id !== id);
    trashedBinderIds.value = [...new Set([...trashedBinderIds.value, id])];
    if (activeBinderId.value === id) setTaskContext();
    if (binderDocument.value?.binderId === id) {
      binderDocument.value = null;
      selectedFile.value = null;
      editorSurface.closeEditor();
    }
  }
  function openBinderDocument(id: string, title: string, content: string, baseHash = "", readOnly = false) {
    activeBinderId.value = id;
    activeList.value = "";
    const file: WorkflowFile = { id: `binder:${id}`, path: `binder:${id}/${readOnly ? "brief" : "draft"}`, filename: title, content, readOnly, binder: id, binderId: id, baseHash, extension: "md" };
    if (!Object.hasOwn(editorDrafts.value, file.path)) editorBaseHashes.value[file.path] = baseHash;
    file.baseHash = editorBaseHashes.value[file.path] ?? baseHash;
    selectFile(file);
    binderDocument.value = file;
  }
  async function saveBinderDocument(content: string) {
    const file = binderDocument.value;
    if (!file || file.readOnly) throw new Error("Open an editable binder draft first");
    const response = await fetch(`${API}/api/binder/${encodeURIComponent(file.binderId!)}/draft`, {
      method: "PATCH", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content, expected_base_hash: file.baseHash }), signal: AbortSignal.timeout(15000),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.message || data.error || "Could not save binder draft");
    file.baseHash = data.draft_sha256;
    editorBaseHashes.value[file.path] = data.draft_sha256;
    file.content = content;
    editorSurface.updateContent(content);
    delete editorDrafts.value[editorKey.value];
  }
  async function createTask(title: string, board = activeList.value || "inbox", binder = activeBinderId.value, group = "") {
    const response = await fetch(`${API}/api/workflow/tasks`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ title, board, binder, group, mission: activeMissionId.value }), signal: AbortSignal.timeout(8000) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Could not create task");
    await fetchTasks(true);
    const task = tasks.value.find(task => task.id === data.updated.id);
    if (task) openTask(task);
    return data.updated;
  }
  async function duplicateTask(taskId: string, destination: { board?: string; binder?: string; group?: string } = {}) {
    const response = await fetch(`${API}/api/workflow/tasks/${encodeURIComponent(taskId)}/duplicate`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(destination), signal: AbortSignal.timeout(8000) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Could not copy task");
    await fetchTasks(true);
    return data.updated;
  }
  function startTaskDrag(event: DragEvent, task: WorkflowTask) {
    event.dataTransfer?.setData("application/x-ucore-task", task.id);
    event.dataTransfer?.setData("text/plain", task.id);
    if (event.dataTransfer) event.dataTransfer.effectAllowed = "copyMove";
  }
  async function dropTask(event: DragEvent, destination: { board?: string; binder?: string; group?: string; status?: string }) {
    const taskId = event.dataTransfer?.getData("application/x-ucore-task");
    if (!taskId) return;
    if (event.altKey || event.ctrlKey) await duplicateTask(taskId, destination);
    else await patchTask(taskId, destination);
  }

  async function preflightOrBlock(capability: string): Promise<boolean> {
    try {
      const result = await ensureCapabilityReady(capability);
      capabilityRepairs.value[capability] = result;
      return true;
    } catch (e: any) {
      const preflight = e?.preflight as CapabilityPreflightResult | undefined;
      if (preflight) {
        capabilityRepairs.value[capability] = preflight;
        error.value = `Capability '${capability}' is not ready. Complete repair steps before retrying.`;
      } else {
        error.value =
          e?.message || `Capability preflight failed: ${capability}`;
      }
      return false;
    }
  }

  // ── Task desk: evidence trail and bounded delegation ──────────────
  const evidenceSummary = ref<Record<string, WorkflowEvidenceRecord | null>>({});
  const taskEvidence = ref<WorkflowEvidenceRecord[]>([]);
  const evidenceLoading = ref(false);
  const evidenceError = ref("");
  const deskPane = ref<"artifact" | "evidence">("artifact");
  const deskThreadOpen = ref(false);
  const delegationBusy = ref(false);
  const delegationError = ref("");
  const delegationGaps = ref<Record<string, CapabilityPreflightResult>>({});

  /** One-line trail summary for a collapsed rail card. */
  function evidenceLine(taskId: string): string {
    const record = evidenceSummary.value[taskId];
    return record ? `${record.kind}: ${record.title}` : "";
  }

  async function fetchEvidenceSummary(ids?: string[]): Promise<void> {
    const list = (ids ?? [...new Set(relatedTasks.value.map(task => task.id))]).slice(0, 200);
    if (!list.length) return;
    try {
      const response = await fetch(
        `${API}/api/workflow/tasks/evidence-summary?ids=${encodeURIComponent(list.join(","))}`,
        { signal: AbortSignal.timeout(8000) },
      );
      if (!response.ok) return; // The rail line is context, never a blocker.
      const data = await response.json();
      evidenceSummary.value = { ...evidenceSummary.value, ...(data.summaries || {}) };
    } catch { /* a missing trail must not break the task list */ }
  }

  async function fetchTaskEvidence(taskId: string, limit = 100): Promise<WorkflowEvidenceRecord[]> {
    evidenceLoading.value = true;
    evidenceError.value = "";
    try {
      const response = await fetch(
        `${API}/api/workflow/tasks/${encodeURIComponent(taskId)}/evidence?limit=${limit}`,
        { signal: AbortSignal.timeout(8000) },
      );
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.error || "Could not load the task trail");
      taskEvidence.value = Array.isArray(data.records) ? data.records : [];
      return taskEvidence.value;
    } catch (failure) {
      evidenceError.value = failure instanceof Error ? failure.message : "Could not load the task trail";
      taskEvidence.value = [];
      return [];
    } finally { evidenceLoading.value = false; }
  }

  function setDeskPane(pane: "artifact" | "evidence") {
    deskPane.value = pane;
    if (pane === "evidence" && selectedTask.value) void fetchTaskEvidence(selectedTask.value.id);
  }

  function toggleDeskThread(open?: boolean) {
    deskThreadOpen.value = open ?? !deskThreadOpen.value;
  }

  async function delegateTask(
    taskId: string,
    instruction: string,
    capabilities?: string[],
  ): Promise<DelegationResult | null> {
    delegationBusy.value = true;
    delegationError.value = "";
    delegationGaps.value = {};
    try {
      const response = await fetch(
        `${API}/api/workflow/tasks/${encodeURIComponent(taskId)}/delegate`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            instruction,
            ...(capabilities?.length ? { capabilities } : {}),
          }),
          signal: AbortSignal.timeout(130_000),
        },
      );
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        if (data?.capabilities && typeof data.capabilities === "object") {
          delegationGaps.value = data.capabilities;
        }
        throw new Error(data?.error || `Delegation failed (HTTP ${response.status})`);
      }
      await fetchTaskEvidence(taskId);
      await fetchEvidenceSummary([taskId]);
      return data as DelegationResult;
    } catch (failure) {
      delegationError.value = failure instanceof Error ? failure.message : "Delegation failed";
      return null;
    } finally { delegationBusy.value = false; }
  }

  const recheckingCapabilities = ref(false);

  async function retryCapabilityPreflight(): Promise<void> {
    if (recheckingCapabilities.value) return;
    recheckingCapabilities.value = true;
    try {
      const blocked = Object.values(capabilityRepairs.value)
        .filter((item) => !item.ready)
        .map((item) => item.capability);
      await fetchAll();
      await Promise.all(blocked.map((capability) => preflightOrBlock(capability)));
      if (Object.values(capabilityRepairs.value).every((item) => item.ready)) {
        error.value = null;
      }
    } finally {
      recheckingCapabilities.value = false;
    }
  }

  function setTab(tab: WorkflowTab) {
    if (tab === "editor" && selectedTask.value) {
      setTaskContext(selectedTask.value.board, selectedTask.value.binder || "", false);
    } else if (tab === "editor" && binderDocument.value) {
      activeList.value = "";
      activeBinderId.value = binderDocument.value.binderId || "";
    }
    activeTab.value = tab;
  }

  const activeTasks = computed(() => {
    return tasks.value.filter((task) => !["completed", "superseded", "cancelled", "archived"].includes(task.status));
  });

  const flowLogTasks = computed(() => {
    return [...tasks.value.filter((task) => task.status === "completed")].sort(
      (a, b) =>
        String(b.completedAt || "").localeCompare(String(a.completedAt || "")),
    );
  });

  const tasksByStatus = computed(() => {
    const groups: Record<string, WorkflowTask[]> = {
      todo: [],
      "in-progress": [],
      review: [],
      blocked: [],
      completed: [],
    };
    for (const t of activeTasks.value) {
      if (!groups[t.status]) groups[t.status] = [];
      groups[t.status].push(t);
    }
    return groups;
  });

  const totalTasks = computed(() => tasks.value.length);
  const inProgressCount = computed(
    () => activeTasks.value.filter((t) => t.status === "in-progress").length,
  );
  const completedCount = computed(() => flowLogTasks.value.length);

  /** Fetch overall workflow status from user endpoint with legacy fallback */
  async function fetchWorkflowStatus(): Promise<void> {
    loading.value = true;
    error.value = null;
    try {
      let res = await fetch(`${API}/api/user/workflow/status`, {
        signal: AbortSignal.timeout(8000),
      });
      if (res.status === 404) {
        res = await fetch(`${API}/api/system/workflow`, {
          signal: AbortSignal.timeout(8000),
        });
      }
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      workflowStatus.value = data;
      // Populate tasks from tasker boards if available
      if (data.tasker?.boards) {
        // Merge counts into missions for now
      }
    } catch (e: any) {
      error.value = e.message || "Failed to fetch workflow status";
      console.warn("Workflow status fetch failed, keeping last loaded data", e);
    } finally {
      loading.value = false;
    }
  }

  /** Fetch tasks from backend /api/workflow/tasks */
  let tasksFetch: Promise<void> | null = null;
  async function fetchTasks(force = false): Promise<void> {
    if (tasksFetch) { await tasksFetch; if (!force) return; }
    const work = fetchTasksSnapshot();
    tasksFetch = work;
    try { await work; } finally { if (tasksFetch === work) tasksFetch = null; }
  }
  async function fetchTasksSnapshot(): Promise<void> {
    taskError.value = null;
    if (!(await preflightOrBlock("workflow.run"))) return;
    loading.value = true;
    error.value = null;
    try {
      const res = await fetch(`${API}/api/workflow/tasks?scope=user`, {
        signal: AbortSignal.timeout(8000),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      if (Array.isArray(data.tasks)) {
        const mapped = data.tasks.map((t: any) =>
          normalizeWorkflowTask({
            id: t.id || t.source_id || "",
            title: t.title || "Untitled",
            status: t.status || "todo",
            priority: t.priority || "medium",
            board: t.board || "general",
            tags: Array.isArray(t.tags)
              ? t.tags.map((tag: unknown) => String(tag))
              : [],
            description: t.description || t.summary || "",
            due: t.due,
            binder: t.binder,
            mission: t.mission,
            group: t.group || "",
            workspace: t.workspace,
            workflowType: t.workflow_type || t.workflowType,
            approval_status: t.approval_status,
            action_type: t.action_type,
            summary: t.summary,
            notes: t.notes,
            assetPaths: Array.isArray(t.asset_paths)
              ? t.asset_paths.map((path: unknown) => String(path))
              : Array.isArray(t.assetPaths)
                ? t.assetPaths.map((path: unknown) => String(path))
                : [],
            steps: Array.isArray(t.steps)
              ? t.steps.map((step: any, index: number) => ({
                  id:
                    step.id ||
                    `${t.id || t.source_id || "task"}:step-${index + 1}`,
                  title: step.title || `Step ${index + 1}`,
                  status: step.status || "todo",
                  notes: step.notes || "",
                  summary: step.summary || "",
                  assetPaths: Array.isArray(step.assetPaths)
                    ? step.assetPaths.map((path: unknown) => String(path))
                    : [],
                }))
              : undefined,
            completedAt: t.completed_at || t.completedAt || null,
          }),
        );
        tasks.value = mapped;
      }
    } catch (e: any) {
      taskError.value = e.message || "Failed to fetch tasks";
      error.value = taskError.value;
      console.warn("Tasks fetch failed, keeping last loaded data", e);
    } finally {
      loading.value = false;
    }
  }

  async function patchTask(
    taskId: string,
    patch: WorkflowTaskPatch,
  ): Promise<WorkflowTask> {
    if (!(await preflightOrBlock("workflow.run"))) {
      throw new Error("workflow.run capability not ready");
    }

    const res = await fetch(
      `${API}/api/workflow/tasks/${encodeURIComponent(taskId)}`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
        signal: AbortSignal.timeout(8000),
      },
    );
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }

    const data = await res.json();
    const updated = data?.updated || {};
    const existing = tasks.value.find((task) => task.id === taskId);
    const mapped: WorkflowTask = normalizeWorkflowTask({
      id: String(updated.id || taskId),
      title: String(updated.title || "Untitled"),
      status: String(updated.status || "todo"),
      priority: String(updated.priority || "medium") as
        | "low"
        | "medium"
        | "high",
      board: String(updated.board || "general"),
      tags: Array.isArray(updated.tags)
        ? updated.tags.map((tag: unknown) => String(tag))
        : [],
      description: String(updated.description || updated.body || ""),
      due: updated.due ?? existing?.due,
      binder: String(updated.binder ?? patch.binder ?? existing?.binder ?? ""),
      mission: String(updated.mission ?? patch.mission ?? existing?.mission ?? ""),
      group: String(updated.group ?? patch.group ?? existing?.group ?? ""),
      workspace: String(
        updated.workspace || existing?.workspace || "User Vault",
      ),
      approval_status: updated.approval_status ?? existing?.approval_status,
      action_type: updated.action_type ?? existing?.action_type,
      workflowType: (updated.workflow_type || updated.workflowType ||
        existing?.workflowType ||
        "user") as "user" | "developer" | "system" | "autonomous",
      summary: String(updated.summary || existing?.summary || ""),
      notes: String(updated.notes || existing?.notes || ""),
      assetPaths: Array.isArray(updated.assetPaths)
        ? updated.assetPaths.map((path: unknown) => String(path))
        : existing?.assetPaths || [],
      steps: Array.isArray(updated.steps)
        ? updated.steps.map((step: any, index: number) => ({
            id: step.id || `${taskId}:step-${index + 1}`,
            title: step.title || `Step ${index + 1}`,
            status: step.status || "todo",
            notes: step.notes || "",
            summary: step.summary || "",
            assetPaths: Array.isArray(step.assetPaths)
              ? step.assetPaths.map((path: unknown) => String(path))
              : [],
          }))
        : existing?.steps,
      completedAt:
        updated.completedAt ||
        updated.completed_at ||
        (String(updated.status || existing?.status || "todo") === "completed"
          ? existing?.completedAt || new Date().toISOString()
          : null),
    });

    const idx = tasks.value.findIndex((task) => task.id === taskId);
    if (idx >= 0) tasks.value[idx] = mapped;
    else tasks.value.push(mapped);
    if (selectedTask.value?.id === taskId) {
      selectedTask.value = mapped;
      if (activeTab.value === "editor") {
        setTaskContext(mapped.board, mapped.binder || "", false);
      }
    }
    if ("body" in patch) delete editorDrafts.value[`task:${taskId}`];
    return mapped;
  }

  /** Fetch mission/task/binder projections from /api/knowledge/adapter/mission-task-binder */
  async function fetchMissionTaskBinder(workspaceId?: string): Promise<void> {
    if (!(await preflightOrBlock("knowledge.search"))) return;
    loading.value = true;
    error.value = null;
    try {
      const params = new URLSearchParams({ limit: "100" });
      if (workspaceId) params.set("workspace_id", workspaceId);
      const res = await fetch(
        `${API}/api/knowledge/adapter/mission-task-binder?${params.toString()}`,
        {
          signal: AbortSignal.timeout(8000),
        },
      );
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      if (Array.isArray(data.rows)) {
        missionTaskBinderRows.value = data.rows;
        // Build missions from unique mission values
        const missionMap = new Map<string, MissionTaskBinderRow[]>();
        for (const row of data.rows) {
          const key = row.mission || "Unknown Mission";
          if (!missionMap.has(key)) missionMap.set(key, []);
          missionMap.get(key)!.push(row);
        }
        missions.value = Array.from(missionMap.entries()).map(
          ([title, rows], idx) => ({
            id: `mtb-${idx}`,
            title,
            status: "active",
            priority: "medium",
            description: `${rows.length} tasks across ${new Set(rows.map((r) => r.binder)).size} binders`,
            taskIds: rows.map((r) => r.task),
          }),
        );
      }
    } catch (e: any) {
      error.value = e.message || "Failed to fetch mission/task binder data";
      console.warn("Mission/task binder fetch failed, keeping last loaded data", e);
    } finally {
      loading.value = false;
    }
  }

  /** Fetch workflow definitions from /api/workflows */
  async function fetchWorkflowDefinitions(): Promise<void> {
    if (!(await preflightOrBlock("workflow.run"))) return;
    loading.value = true;
    error.value = null;
    try {
      const res = await fetch(`${API}/api/workflows`, {
        signal: AbortSignal.timeout(8000),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      if (Array.isArray(data.workflows)) {
        workflowDefinitions.value = data.workflows;
      }
    } catch (e: any) {
      error.value = e.message || "Failed to fetch workflow definitions";
      console.warn("Workflow definitions fetch failed", e);
    } finally {
      loading.value = false;
    }
  }

  /** Fetch recent workflow runs from /api/workflows/runs */
  async function fetchWorkflowRuns(): Promise<void> {
    if (!(await preflightOrBlock("workflow.run"))) return;
    loading.value = true;
    error.value = null;
    try {
      const res = await fetch(`${API}/api/workflows/runs?limit=20`, {
        signal: AbortSignal.timeout(8000),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      if (Array.isArray(data.runs)) {
        workflowRuns.value = data.runs;
      }
    } catch (e: any) {
      error.value = e.message || "Failed to fetch workflow runs";
      console.warn("Workflow runs fetch failed", e);
    } finally {
      loading.value = false;
    }
  }

  /**
   * Fetch unified Queue receipts from GET /api/queue (read-only).
   * With a mission selected, only explicit-mission receipts are returned;
   * otherwise every source contributes with its mission badge (or none).
   */
  async function fetchQueue(limit = 50): Promise<void> {
    try {
      const params = new URLSearchParams({ limit: String(limit) });
      if (activeMissionId.value) params.set("mission_id", activeMissionId.value);
      const res = await fetch(`${API}/api/queue?${params.toString()}`, {
        signal: AbortSignal.timeout(8000),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      if (Array.isArray(data.jobs)) queueReceipts.value = data.jobs;
    } catch (e: any) {
      // The unified projection is supplementary; per-source sections stand alone.
      console.warn("Unified queue fetch failed", e);
    }
  }

  /** Read reviewed schedules and their recent occurrences (read-only). */
  async function fetchSchedules(limit = 5): Promise<void> {
    try {
      const res = await fetch(`${API}/api/host/schedules?limit=${limit}`, {
        signal: AbortSignal.timeout(8000),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      if (Array.isArray(data.schedules)) {
        schedules.value = data.schedules;
      }
    } catch (e: any) {
      // Scheduled work is supplementary here; the runs list still stands alone.
      console.warn("Schedule fetch failed", e);
    }
  }

  /** Create, revise or remove a reviewed schedule (owner/wizard + confirm header). */
  async function writeSchedule(
    method: "POST" | "PATCH" | "DELETE",
    path: string,
    body?: Record<string, unknown>,
  ): Promise<string | null> {
    try {
      const res = await fetch(`${API}${path}`, {
        method,
        headers: { "Content-Type": "application/json", "x-ucore-confirm": "true" },
        body: body ? JSON.stringify(body) : undefined,
        signal: AbortSignal.timeout(8000),
      });
      if (!res.ok) {
        const payload = await res.json().catch(() => ({}));
        return String(payload.error || `HTTP ${res.status}`);
      }
      await fetchSchedules();
      return null;
    } catch (e: any) {
      return e.message || "Schedule change failed";
    }
  }

  function createSchedule(input: Record<string, unknown>): Promise<string | null> {
    return writeSchedule("POST", "/api/host/schedules", input);
  }

  function updateSchedule(scheduleId: string, patch: Record<string, unknown>): Promise<string | null> {
    return writeSchedule("PATCH", `/api/host/schedules/${encodeURIComponent(scheduleId)}`, patch);
  }

  function deleteSchedule(scheduleId: string): Promise<string | null> {
    return writeSchedule("DELETE", `/api/host/schedules/${encodeURIComponent(scheduleId)}`);
  }

  // ── Recipe authoring (ac963 S5): compile → review → run once ──────
  const recipeText = ref<string>("");
  const recipeDiagnostics = ref<Array<{ line: number; code: string; message: string }>>([]);
  const recipeReview = ref<{ name: string; version: string; version_hash: string; inputs: Record<string, string>; outputs: Record<string, string>; steps: Array<{ type: string; skill_id: string; params: Record<string, unknown>; into?: string | null }> } | null>(null);
  const recipeBusy = ref(false);
  const recipeError = ref<string | null>(null);
  const recipeWorkflowId = ref("");
  const recipeRunId = ref("");

  async function compileRecipe(text: string): Promise<boolean> {
    recipeBusy.value = true;
    recipeError.value = null;
    try {
      const res = await fetch(`${API}/api/workflows/recipes/compile`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ recipe_text: text }),
        signal: AbortSignal.timeout(15000),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
      recipeDiagnostics.value = Array.isArray(data.diagnostics) ? data.diagnostics : [];
      recipeReview.value = data.ok ? data : null;
      recipeText.value = text;
      return Boolean(data.ok);
    } catch (e: any) {
      recipeError.value = e.message || "Recipe validation failed";
      recipeReview.value = null;
      return false;
    } finally { recipeBusy.value = false; }
  }

  async function saveRecipeWorkflow(text: string): Promise<string | null> {
    recipeBusy.value = true;
    recipeError.value = null;
    try {
      const version = recipeReview.value?.version || "";
      const res = await fetch(`${API}/api/workflows`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: recipeReview.value?.name || "Recipe workflow", recipe_text: text, recipe_version: version }),
        signal: AbortSignal.timeout(15000),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        if (Array.isArray(data.diagnostics)) recipeDiagnostics.value = data.diagnostics;
        throw new Error(data.error || `HTTP ${res.status}`);
      }
      recipeWorkflowId.value = String(data.id || "");
      recipeText.value = text;
      await fetchWorkflowDefinitions();
      return recipeWorkflowId.value;
    } catch (e: any) {
      recipeError.value = e.message || "Could not save recipe workflow";
      return null;
    } finally { recipeBusy.value = false; }
  }

  /** Run once: mint one idempotency key per invocation; 202 polls via runs fetch. */
  async function runRecipeOnce(workflowId: string, input: Record<string, string>): Promise<string | null> {
    recipeBusy.value = true;
    recipeError.value = null;
    try {
      const key = `recipe-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
      const res = await fetch(`${API}/api/workflows/${encodeURIComponent(workflowId)}/run`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "Idempotency-Key": key },
        body: JSON.stringify({ input }),
        signal: AbortSignal.timeout(15000),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
      recipeRunId.value = String(data.run_id || "");
      await fetchWorkflowRuns();
      return recipeRunId.value || null;
    } catch (e: any) {
      recipeError.value = e.message || "Run once failed to admit";
      return null;
    } finally { recipeBusy.value = false; }
  }

  /** Request cooperative cancellation of a running workflow run. */
  async function cancelRun(runId: string): Promise<boolean> {
    return controlRun(runId, 'cancel');
  }

  /** Resume a stopped run from its last checkpoint. */
  async function resumeRun(runId: string): Promise<boolean> {
    return controlRun(runId, 'resume');
  }

  async function controlRun(runId: string, action: 'cancel' | 'resume'): Promise<boolean> {
    if (!(await preflightOrBlock("workflow.run"))) return false;
    error.value = null;
    try {
      const res = await fetch(`${API}/api/workflows/runs/${encodeURIComponent(runId)}/${action}`, {
        method: "POST",
        signal: AbortSignal.timeout(8000),
      });
      if (!res.ok) {
        const payload = await res.json().catch(() => ({}));
        throw new Error(payload.error || `HTTP ${res.status}`);
      }
      await fetchWorkflowRuns();
      return true;
    } catch (e: any) {
      error.value = e.message || `Failed to ${action} the run`;
      return false;
    }
  }

  /** Fetch all data for the current surface at once */
  async function fetchAll(): Promise<void> {
    await Promise.allSettled([
      fetchBinders(),
      fetchMissions(),
      fetchWorkflowStatus(),
      fetchTasks(),
      fetchWorkflowDefinitions(),
      fetchWorkflowRuns(),
    ]);
    // Read-only dashboard hydration is resilient across older uCore backends.
    // When cached/seeded tasks are available, optional 404s must not replace a
    // usable workflow with a blocking error banner. Mutations still perform
    // strict capability preflight in patch/archive/reset actions.
    if (tasks.value.length > 0 || missions.value.length > 0) {
      error.value = null;
    }
  }

  async function archiveUserWorkflow(reason = "manual"): Promise<unknown> {
    const res = await fetch(`${API}/api/user/workflow/archive`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason }),
      signal: AbortSignal.timeout(30000),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return await res.json();
  }

  async function resetUserWorkflow(reason = "reset"): Promise<unknown> {
    const res = await fetch(`${API}/api/user/workflow/reset`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason }),
      signal: AbortSignal.timeout(60000),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    await fetchAll();
    return data;
  }

  async function seedUserWorkflow(reason = "seed-only"): Promise<unknown> {
    const res = await fetch(`${API}/api/user/workflow/seed`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason }),
      signal: AbortSignal.timeout(30000),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    await fetchAll();
    return data;
  }

  /**
   * Select a task for viewing/editing.
   *
   * When `openSideEditor` is true (default), the side-column editor opens
   * alongside the current tab.  Set it to `false` when the caller manages
   * its own inline editor (e.g. TasksPanel code-only view).
   */
  function selectTask(task: WorkflowTask, openSideEditor = true) {
    editorSurface.closeEditor();
    binderDocument.value = null;
    selectedFile.value = null;
    selectedTask.value = task;
    editorOpen.value = openSideEditor;
    // Stay on the current tab — TasksPanel controls its own inline editor
  }

  async function openVaultDocument(path: string, filename: string, binder: string) {
    const workspace = useWorkspaceStore();
    workspace.error = "";
    await workspace.selectFile({ id: path, path, name: filename, type: "file", extension: "md" });
    const file = editorSurface.currentFile.value;
    if (!file || file.path !== path || (workspace.error && workspace.error !== "Offline copy")) {
      throw new Error(workspace.error || "Could not open document");
    }
    selectFile({ ...file, id: path, binder, readOnly: Boolean(file.readOnly) });
  }

  function selectFile(file: WorkflowFile) {
    if (!file.binderId) {
      activeBinderId.value = binders.value.find(binder => binder.id === file.binder)?.id || "";
      activeList.value = "";
    }
    binderDocument.value = null;
    selectedTask.value = null;
    selectedFile.value = {
      ...file,
      binder: file.binder || "",
    };
    editorSurface.openFile({
      path: selectedFile.value.path,
      filename: selectedFile.value.filename,
      content: selectedFile.value.content,
      extension: selectedFile.value.extension,
      readOnly: selectedFile.value.readOnly,
      version: selectedFile.value.version,
    });
    editorOpen.value = true;
    activeTab.value = "editor";
  }

  function updateTaskNotes(taskId: string, notes: string) {
    const task = tasks.value.find((item) => item.id === taskId);
    if (!task) return;
    task.notes = notes;
  }

  function updateTaskSummary(taskId: string, summary: string) {
    const task = tasks.value.find((item) => item.id === taskId);
    if (!task) return;
    task.summary = summary;
  }

  function updateTaskStep(
    taskId: string,
    stepId: string,
    patch: Partial<WorkflowStep>,
  ) {
    const task = tasks.value.find((item) => item.id === taskId);
    if (!task || !task.steps) return;
    const step = task.steps.find((item) => item.id === stepId);
    if (!step) return;
    Object.assign(step, patch);
  }

  function cycleTaskStep(taskId: string, stepId: string) {
    const task = tasks.value.find((item) => item.id === taskId);
    if (!task || !task.steps) return;
    const step = task.steps.find((item) => item.id === stepId);
    if (!step) return;
    step.status = nextStepStatus(step.status);
    const nextStatus = deriveTaskStatusFromSteps(task.steps);
    task.status = nextStatus;
    task.completedAt =
      nextStatus === "completed"
        ? task.completedAt || new Date().toISOString()
        : null;
  }

  function updateTaskStatus(taskId: string, status: string) {
    const task = tasks.value.find((item) => item.id === taskId);
    if (!task) return;
    task.status = status;
    task.completedAt =
      status === "completed"
        ? task.completedAt || new Date().toISOString()
        : null;
  }

  function updateTaskAssetPaths(taskId: string, assetPaths: string[]) {
    const task = tasks.value.find((item) => item.id === taskId);
    if (!task) return;
    task.assetPaths = assetPaths;
  }

  function ensureDefaultEditorFile() {
    if (selectedTask.value || selectedFile.value) {
      return;
    }
    selectedFile.value = { ...DEFAULT_EDITOR_FILE };
    editorSurface.openFile({
      path: selectedFile.value.path,
      filename: selectedFile.value.filename,
      content: selectedFile.value.content,
      extension: selectedFile.value.extension,
      readOnly: selectedFile.value.readOnly,
    });
    editorOpen.value = true;
  }

  function closeEditor() {
    editorOpen.value = false;
    selectedTask.value = null;
    selectedFile.value = null;
    editorSurface.closeEditor();
  }

  function updateEditorContent(value: string) {
    if (editorKey.value) editorDrafts.value[editorKey.value] = value;
    if (!selectedTask.value) editorSurface.updateContent(value);
  }

  // toggleEditorPane and togglePaneLayout deprecated with side-by-side editor

  function setEditorMode(mode: "prose" | "code") {
    editorMode.value = mode;
    try {
      localStorage.setItem(EDITOR_MODE_KEY, mode);
    } catch {
      // no-op: persistence is best-effort in restricted environments
    }
  }

  return {
    activeList, activeBinderId, binderStage, binderCreateRequested, binders, binderDocument, editorDrafts,
    taskLists, binderChoices, scopedTasks, orderedContextTasks, relatedTasks, locationLabel, editorKey, hasEditorDraft,
    setTaskContext, showList, showBinder, requestBinderCreation, openTask, openBinderDocument, saveBinderDocument, fetchBinders, renameBinder, deleteBinder,
    createTask, duplicateTask, startTaskDrag, dropTask, fetchLists, createList,
    activeTab,
    tasks,
    activeTasks,
    flowLogTasks,
    missions, activeMissionId, missionTasks, selectMission, fetchMissions, createMission, updateMission,
    selectedTask,
    // Task desk: evidence + bounded delegation
    evidenceSummary,
    taskEvidence,
    evidenceLoading,
    evidenceError,
    deskPane,
    deskThreadOpen,
    delegationBusy,
    delegationError,
    delegationGaps,
    evidenceLine,
    fetchEvidenceSummary,
    fetchTaskEvidence,
    setDeskPane,
    toggleDeskThread,
    delegateTask,
    selectedFile,
    editorOpen,

    editorMode,
    loading,
    error,
    taskError,
    workflowStatus,
    missionTaskBinderRows,
    workflowDefinitions,
    workflowRuns,
    queueReceipts,
    fetchQueue,
    schedules,
    fetchSchedules,
    createSchedule,
    updateSchedule,
    deleteSchedule,
    capabilityRepairs,
    totalTasks,
    inProgressCount,
    completedCount,
    tasksByStatus,
    setTab,
    selectTask,
    selectFile, openVaultDocument,
    updateTaskNotes,
    updateTaskSummary,
    updateTaskStep,
    cycleTaskStep,
    updateTaskStatus,
    updateTaskAssetPaths,
    ensureDefaultEditorFile,
    closeEditor,
    updateEditorContent,

    setEditorMode,
    fetchWorkflowStatus,
    fetchTasks,
    fetchMissionTaskBinder,
    fetchWorkflowDefinitions,
    fetchWorkflowRuns,
    cancelRun,
    resumeRun,
    recipeText,
    recipeDiagnostics,
    recipeReview,
    recipeBusy,
    recipeError,
    recipeWorkflowId,
    recipeRunId,
    compileRecipe,
    saveRecipeWorkflow,
    runRecipeOnce,
    fetchAll,
    retryCapabilityPreflight,
    recheckingCapabilities,
    patchTask,
    archiveUserWorkflow,
    resetUserWorkflow,
    seedUserWorkflow,
  };
});
