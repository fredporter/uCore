/**
 * @module stores/chat
 * @description Chat state — messages, conversations, model selection, agent mode.
 * Ported from AssistUISurface.tsx local state (React).
 */
import { defineStore } from 'pinia'
import { ref, computed, watch } from 'vue'
import { useIdentityStore } from './identity'

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  timestamp: Date
}

export interface Conversation {
  id: string
  title: string
  messages: ChatMessage[]
  model: string
  createdAt: string
  updatedAt: string
}

export interface ModelOption {
  id: string
  provider: string
  name: string
  cost?: string
}

export interface PromptCard {
  id: string
  icon: string
  label: string
  context?: string
}

export interface PlanStep {
  description: string
  tool: string | null
  done: boolean
}

export interface BudgetStatus {
  ok: boolean
  daily_remaining: number | null
  warning: string | null
  circuit_breaker?: boolean
}

import { OLLAMA_API, SNACKBAR_API } from '@/api/base'

const LOCAL_ASSISTANT_MODEL = 'qwen2.5-coder:3b'
const LOCAL_ASSISTANT_SYSTEM = `You are Local Assistant for uDOS and uCode. Help with
uCore surfaces, uFlow tasks and workflows, uCode/GridCore development, repository
review, vault organization, and offline planning. Be concise, practical, and clearly
state when an operation requires a connected uCore service.`

function generateId(): string {
  return `conv-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
}

function msgId(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`
}

// ─── Persistence ───────────────────────────────────────────────────

function loadConversations(pid: string = 'default'): Conversation[] {
  try {
    const raw = localStorage.getItem(`assistui-conversations-${pid}`) || (pid === 'default' ? localStorage.getItem('assistui-conversations') : null)
    if (!raw) return []
    return JSON.parse(raw)
  } catch {
    return []
  }
}

function persistConversations(convs: Conversation[], pid: string = 'default') {
  localStorage.setItem(`assistui-conversations-${pid}`, JSON.stringify(convs))
}

// ─── Store ─────────────────────────────────────────────────────────

export async function streamChat(
  message: string,
  model: string | undefined,
  history: Pick<ChatMessage, 'role' | 'content'>[],
  onText: (text: string) => void,
): Promise<void> {
  const res = await fetch(`${SNACKBAR_API}/api/chat/stream`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message, model, history }),
    signal: AbortSignal.timeout(60000),
  })

  if (!res.ok) throw new Error(`API returned ${res.status}`)

  const reader = res.body?.getReader()
  if (!reader) throw new Error('No response body')

  const decoder = new TextDecoder()
  let buffer = ''
  let received = false

  while (true) {
    const { done, value } = await reader.read()
    if (done) break

    buffer += decoder.decode(value, { stream: true })
    const lines = buffer.split('\n')
    buffer = lines.pop() || ''

    for (const line of lines) {
      if (line.startsWith('data: ')) {
        const data = line.slice(6).trim()
        if (!data || data === '[DONE]') continue
        let parsed
        try {
          parsed = JSON.parse(data)
        } catch {
          continue
        }
        if (parsed.system) { received = true; onText(`${parsed.system}\n\n`) }
        if (parsed.token) { received = true; onText(parsed.token) }
        if (parsed.error) { received = true; onText(`\n\n${parsed.error}`) }
      }
    }
  }

  // Sprint 1G: a stream that ends with only [DONE] produced nothing visible.
  // Surface it instead of leaving a blank assistant bubble; callers fall back
  // (store) or restore the draft (OverlayLayer) on throw.
  if (!received) throw new Error('Model returned an empty stream')
}

export const useChatStore = defineStore('chat', () => {
  const identityStore = useIdentityStore()
  const profileId = computed(() => identityStore.activeProfileId || 'default')

  // State
  const messages = ref<ChatMessage[]>([welcomeMessage()])
  const input = ref('')
  const loading = ref(false)
  const snackbarStatus = ref<'checking' | 'online' | 'offline'>('checking')
  const promptMode = ref<'chat' | 'plan' | 'act' | 'workflow'>('chat')
  const prompts = ref<PromptCard[]>(DEFAULT_PROMPTS)
  const models = ref<ModelOption[]>([
    { id: 'auto', provider: 'local Ollama', name: 'Local Assistant', cost: 'free' },
    { id: 'llama3.2', provider: 'ollama', name: 'Llama 3.2', cost: 'free' },
    { id: 'mistral', provider: 'ollama', name: 'Mistral', cost: 'free' },
    { id: 'openrouter/free', provider: 'openrouter-free', name: 'OpenRouter Free Models', cost: 'free' },
    { id: 'gpt-4o', provider: 'openrouter', name: 'GPT-4o', cost: 'mid-range' },
  ])
  const selectedModel = ref('auto')
  const conversations = ref<Conversation[]>(loadConversations(profileId.value))
  const activeConversation = ref<string | null>(null)
  const budgetStatus = ref<BudgetStatus>({ ok: true, daily_remaining: null, warning: null })
  const planSteps = ref<PlanStep[]>([])
  const historySynced = ref(false)

  watch(profileId, () => {
    activeConversation.value = null
    clearChat()
    void restoreHistory()
  })

  // Computed
  const hasMessages = computed(() => messages.value.length > 1)
  const currentModelName = computed(
    () => models.value.find(m => m.id === selectedModel.value)?.name || selectedModel.value
  )

  // ─── Actions ───────────────────────────────────────────────────

  function welcomeMessage(): ChatMessage {
    return {
      id: 'welcome',
      role: 'assistant',
      content: `I'm your personal assistant — I can help with your vault, tasks, planning, and knowledge.`,
      timestamp: new Date(),
    }
  }

  async function sendMessage(text?: string) {
    const message = (text || input.value).trim()
    if (!message || loading.value) return

    const history = messages.value.map(({ role, content }) => ({ role, content }))
    const model = selectedModel.value === 'auto' ? undefined : selectedModel.value
    messages.value.push({
      id: msgId('user'),
      role: 'user',
      content: message,
      timestamp: new Date(),
    })
    input.value = ''
    loading.value = true

    const assistantId = msgId('assistant')
    messages.value.push({
      id: assistantId,
      role: 'assistant',
      content: '',
      timestamp: new Date(),
    })

    try {
      if (promptMode.value !== 'chat') throw new Error('Use mode-aware chat')
      await streamChat(message, model, history, text => {
        const reply = messages.value.find(item => item.id === assistantId)
        if (reply) reply.content += text
      })
    } catch {
      // Fallback to non-streaming POST
      try {
        const res = await fetch(`${SNACKBAR_API}/api/chat`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            message,
            mode: promptMode.value,
            model,
            history,
          }),
          signal: AbortSignal.timeout(15000),
        })

        if (res.ok) {
          const data = await res.json()
          const msg = messages.value.find(m => m.id === assistantId)
          if (msg) msg.content = data.response || data.message || 'No response received.'
          // Handle plan steps
          if (data.plan_steps && Array.isArray(data.plan_steps)) {
            planSteps.value = data.plan_steps
          }
          // Handle budget info
          if (data.budget) {
            budgetStatus.value = {
              ok: data.budget.ok ?? true,
              daily_remaining: budgetStatus.value.daily_remaining,
              warning: data.budget.warning || null,
            }
          }
        } else {
          throw new Error(`API returned ${res.status}`)
        }
      } catch {
        const msg = messages.value.find(m => m.id === assistantId)
        if (msg) msg.content = await localAssistantFallback(message)
      }
    } finally {
      loading.value = false
    }
  }

  function setPromptMode(mode: 'chat' | 'plan' | 'act' | 'workflow') {
    promptMode.value = mode
    fetchPrompts()
  }

  function setModel(modelId: string) {
    selectedModel.value = modelId
  }

  function clearChat() {
    messages.value = [welcomeMessage()]
    activeConversation.value = null
  }

  function newConversation() {
    saveCurrentConversation()
    clearChat()
  }

  function saveCurrentConversation() {
    if (messages.value.length <= 1) return

    const title = messages.value.find(m => m.role === 'user')?.content.slice(0, 60) || 'New conversation'
    const now = new Date().toISOString()

    if (activeConversation.value) {
      const idx = conversations.value.findIndex(c => c.id === activeConversation.value)
      if (idx !== -1) {
        conversations.value[idx] = {
          ...conversations.value[idx],
          messages: messages.value,
          title,
          model: selectedModel.value,
          updatedAt: now,
        }
      }
    } else {
      const newConv: Conversation = {
        id: generateId(),
        title,
        messages: messages.value,
        model: selectedModel.value,
        createdAt: now,
        updatedAt: now,
      }
      conversations.value.push(newConv)
      activeConversation.value = newConv.id
    }
    persistConversations(conversations.value, profileId.value)
    void persistHistory()
  }

  function loadConversation(convId: string) {
    const conv = conversations.value.find(c => c.id === convId)
    if (!conv) return
    messages.value = conv.messages.map(m => ({ ...m, timestamp: new Date(m.timestamp) }))
    activeConversation.value = convId
  }

  function deleteConversation(convId: string) {
    conversations.value = conversations.value.filter(c => c.id !== convId)
    persistConversations(conversations.value, profileId.value)
    void persistHistory()
    if (activeConversation.value === convId) {
      clearChat()
    }
  }

  async function restoreHistory() {
    const pid = profileId.value
    conversations.value = loadConversations(pid)
    try {
      const response = await fetch(`${SNACKBAR_API}/api/chat/history?profile=${encodeURIComponent(pid)}`, {
        headers: { 'X-Udos-Profile': pid },
        signal: AbortSignal.timeout(3000),
      })
      if (!response.ok) throw new Error(`History returned ${response.status}`)
      const data = await response.json()
      if (Array.isArray(data.conversations) && data.conversations.length) {
        conversations.value = data.conversations
        persistConversations(conversations.value, pid)
        const latest = [...conversations.value].sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))[0]
        if (latest) loadConversation(latest.id)
      }
      historySynced.value = true
    } catch { /* retain the local offline copy */ }
  }

  async function persistHistory() {
    const pid = profileId.value
    try {
      const response = await fetch(`${SNACKBAR_API}/api/chat/history?profile=${encodeURIComponent(pid)}`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Udos-Profile': pid,
        },
        body: JSON.stringify({ conversations: conversations.value }),
        signal: AbortSignal.timeout(3000),
      })
      historySynced.value = response.ok
    } catch { historySynced.value = false }
  }

  async function clearHistory() {
    const pid = profileId.value
    conversations.value = []
    clearChat()
    persistConversations([], pid)
    try {
      const response = await fetch(`${SNACKBAR_API}/api/chat/history?profile=${encodeURIComponent(pid)}`, {
        method: 'DELETE',
        headers: { 'X-Udos-Profile': pid },
        signal: AbortSignal.timeout(3000),
      })
      historySynced.value = response.ok
    } catch { historySynced.value = false }
  }

  async function checkStatus() {
    try {
      const res = await fetch(`${SNACKBAR_API}/api/health`, { signal: AbortSignal.timeout(2000) })
      snackbarStatus.value = res.ok ? 'online' : 'offline'
    } catch {
      snackbarStatus.value = 'offline'
    }
  }

  async function fetchPrompts() {
    try {
      const res = await fetch(`${SNACKBAR_API}/api/chat/prompts?mode=${promptMode.value}`, {
        signal: AbortSignal.timeout(3000),
      })
      if (res.ok) {
        const data = await res.json()
        if (Array.isArray(data.prompts) && data.prompts.length > 0) {
          const valid = data.prompts.filter((p: any) => p.id && p.label && p.icon)
          if (valid.length > 0) prompts.value = valid
        }
      }
    } catch { /* keep defaults */ }
  }

  async function fetchModels() {
    try {
      const res = await fetch(`${SNACKBAR_API}/api/models`, { signal: AbortSignal.timeout(3000) })
      if (res.ok) {
        const data = await res.json()
        if (data.models?.length > 0) {
          models.value = [
            { id: 'auto', provider: 'local Ollama', name: 'Local Assistant', cost: 'free' },
            ...data.models.filter((model: ModelOption) => model.id !== 'auto'),
          ]
        }
      }
    } catch { /* keep defaults */ }

    // Sprint 1G – also load OpenRouter cloud models
    try {
      const cloudRes = await fetch(`${SNACKBAR_API}/api/models/cloud`, { signal: AbortSignal.timeout(3000) })
      if (cloudRes.ok) {
        const cloudData = await cloudRes.json()
        if (cloudData.models?.length > 0) {
          const existing = new Set(models.value.map((m: ModelOption) => m.id))
          const cloudModels = cloudData.models
            .filter((m: ModelOption) => !existing.has(m.id))
            .map((m: ModelOption) => ({
              id: m.id,
              provider: m.provider ?? 'openrouter',
              name: m.name ?? m.id,
              cost: m.cost ?? 'unknown',
            }))
          if (cloudModels.length > 0) {
            models.value = [...models.value, ...cloudModels]
          }
        }
      }
    } catch { /* keep defaults */ }
  }

  async function localAssistantFallback(message: string): Promise<string> {
    try {
      const res = await fetch(`${OLLAMA_API}/api/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          model: LOCAL_ASSISTANT_MODEL,
          stream: false,
          messages: [
            { role: 'system', content: LOCAL_ASSISTANT_SYSTEM },
            ...messages.value
              .filter(m => m.content && m.id !== 'welcome')
              .slice(-8)
              .map(m => ({ role: m.role, content: m.content })),
          ],
        }),
        signal: AbortSignal.timeout(30000),
      })
      if (!res.ok) throw new Error(`Ollama returned ${res.status}`)
      const data = await res.json()
      const content = data.message?.content?.trim()
      if (content) return content
    } catch { /* report the bounded local fallback failure below */ }
    return '**Local Assistant unavailable.** Start Ollama and install `qwen2.5-coder:3b`.'
  }

  async function fetchBudgetStatus() {
    try {
      const res = await fetch(`${SNACKBAR_API}/api/chat/modes`, { signal: AbortSignal.timeout(3000) })
      if (res.ok) {
        const data = await res.json()
        if (data.budget) {
          budgetStatus.value = {
            ok: data.budget.ok ?? true,
            daily_remaining: data.budget.daily_remaining,
            warning: data.budget.warning || null,
            circuit_breaker: data.budget.circuit_breaker,
          }
        }
      }
    } catch { /* keep defaults */ }
  }

  return {
    // State
    messages,
    input,
    loading,
    snackbarStatus,
    promptMode,
    prompts,
    models,
    selectedModel,
    conversations,
    activeConversation,
    budgetStatus,
    planSteps,
    historySynced,
    // Computed
    hasMessages,
    currentModelName,
    // Actions
    sendMessage,
    setPromptMode,
    setModel,
    clearChat,
    newConversation,
    saveCurrentConversation,
    loadConversation,
    deleteConversation,
    restoreHistory,
    persistHistory,
    clearHistory,
    checkStatus,
    fetchPrompts,
    fetchModels,
    fetchBudgetStatus,
    welcomeMessage,
  }
})

// ─── Constants ─────────────────────────────────────────────────────

const DEFAULT_PROMPTS: PromptCard[] = [
  { id: 'resume', icon: 'edit_note', label: 'Pick up where you left off', context: 'Continue your last project' },
  { id: 'research', icon: 'search', label: 'Research a topic & compile binder', context: 'Gather and organise' },
  { id: 'review', icon: 'visibility', label: 'Review recent changes', context: 'Check activity log' },
  { id: 'brainstorm', icon: 'bolt', label: 'Brainstorm ideas', context: 'Creative exploration' },
  { id: 'plan', icon: 'format_list_bulleted', label: 'Plan your week', context: 'Schedule & priorities' },
]

export const ASSISTUI_MODES: { id: string; icon: string; label: string; desc: string }[] = [
  { id: 'chat', icon: 'chat', label: 'Chat', desc: 'Talk with your assistant — ask questions, get help' },
  { id: 'plan', icon: 'psychology', label: 'Plan', desc: 'Research & plan using vaults, repos, and AI' },
  { id: 'act', icon: 'play_arrow', label: 'Act', desc: 'Execute safe vault operations (scrape, save)' },
  { id: 'workflow', icon: 'schedule', label: 'Workflow', desc: 'Tasks, missions, planning, and binder' },
]
