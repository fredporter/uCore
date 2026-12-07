import { ROLE_OPTIONS } from '../stores/identity'

/**
 * @module recipes/recipes
 * @description Canonical declarative recipe definitions for USX and GridCore.
 *
 * Models and engines do not write ad-hoc CSS. They emit structured recipe parameters
 * which are translated predictably into validated layout structures.
 */

export type RecipeParadigm = 'usx' | 'gridcore'

export interface BaseRecipe {
  id: string
  recipe: string
  paradigm: RecipeParadigm
  title: string
  description: string
  version: number
}

// ─── 1. USX: Task List Recipe ──────────────────────────────────────
export interface TaskListItem {
  id: string
  title: string
  subtitle?: string
  status: 'pending' | 'in_progress' | 'completed' | 'failed'
  badge?: string
  tags?: string[]
  timestamp?: string
}

export interface TaskListRecipe extends BaseRecipe {
  recipe: 'task-list'
  paradigm: 'usx'
  columns: 1
  collapsibleHistory: boolean
  variableExamples?: { name: string; label: string }[]
  items: TaskListItem[]
}

// ─── 2. USX: Prose Document Recipe ────────────────────────────────
export interface ProseDocumentRecipe extends BaseRecipe {
  recipe: 'prose-document'
  paradigm: 'usx'
  frontmatter: Record<string, string | number | boolean>
  title: string
  intro: string
  callouts: Array<{
    type: 'note' | 'tip' | 'important' | 'warning' | 'caution'
    title: string
    body: string
  }>
  tableData: {
    headers: string[]
    rows: string[][]
  }
  codeSnippet: {
    language: string
    code: string
  }
}

// ─── 3. USX: Card Matrix Recipe ───────────────────────────────────
export interface CardMatrixItem {
  id: string
  title: string
  description: string
  icon: string
  metric?: string
  tag?: string
  accent?: string
  actions?: Array<{ label: string; primary?: boolean; to?: string }>
}

export interface CardMatrixRecipe extends BaseRecipe {
  recipe: 'card-matrix'
  paradigm: 'usx'
  cards: CardMatrixItem[]
}

// ─── 4. USX: Settings Form Recipe ─────────────────────────────────
export interface FormField {
  id: string
  label: string
  type: 'toggle' | 'select' | 'slider' | 'text'
  value: boolean | string | number
  options?: string[]
  min?: number
  max?: number
  helpText?: string
  variable?: string
  required?: boolean
}

export interface SettingsSection {
  id: string
  title: string
  fields: FormField[]
}

export interface SettingsFormRecipe extends BaseRecipe {
  recipe: 'settings-form'
  paradigm: 'usx'
  sections: SettingsSection[]
}

// ─── 5. USX: Story Form Recipe ────────────────
export interface StoryOption {
  id: string
  label: string
  shortcut?: string
  description?: string
}

export interface StoryQuestion {
  id: string
  headline: string
  subtext?: string
  type: 'single-choice' | 'multi-choice' | 'text' | 'scale'
  options?: StoryOption[]
  placeholder?: string
  required?: boolean
}

export interface StoryRecipe extends BaseRecipe {
  recipe: 'story-form'
  paradigm: 'usx'
  questions: StoryQuestion[]
  submitLabel?: string
}

// ─── 6. USX: System Page Recipe ────────────────
export interface SystemPageRecipe extends BaseRecipe {
  recipe: 'system-page'
  paradigm: 'usx'
  code: string // e.g. "S100", "S101", "S300", "S500"
  icon: string
  heading: string
  summary: string
  facts?: Array<{ label: string; value: string; variable?: string }>
  steps: string[]
  suggestions: Array<{ label: string; to: string }>
  actions: Array<{ label: string; variant?: 'primary' | 'secondary' | 'danger'; action: string }>
  footnote: string
}

// ─── 7. USX: Alerts & Notification Suite Recipe ──────────────────
export interface AlertsRecipe extends BaseRecipe {
  recipe: 'alerts-suite'
  paradigm: 'usx'
  curtain: {
    visible: boolean
    severity: 'info' | 'warning' | 'critical' | 'success'
    title: string
    message: string
    actionLabel?: string
    dismissible: boolean
  }
  inlineAlerts: Array<{
    id: string
    severity: 'info' | 'warning' | 'critical' | 'success'
    title: string
    message: string
  }>
  toasts: Array<{
    id: string
    type: 'info' | 'success' | 'warning' | 'error'
    message: string
    actionLabel?: string
  }>
  dialog: {
    type: 'info' | 'warning' | 'critical' | 'success'
    title: string
    message: string
    confirmLabel: string
    cancelLabel?: string
  }
}

// ─── 8. GridCore: Teletext Mode 7 Recipe ──────────────────────────
export interface TeletextRecipe extends BaseRecipe {
  recipe: 'teletext-mode7'
  paradigm: 'gridcore'
  pageNumber: string
  magazine: string
  headerBanner: string
  lines: string[] // 24 lines of 40 columns
}

// ─── 9. GridCore: Terminal ANSI Recipe ────────────────────────────
export interface TerminalRecipe extends BaseRecipe {
  recipe: 'terminal-ansi'
  paradigm: 'gridcore'
  cols: number
  rows: number
  statusBar: string
  splitPanes: Array<{
    title: string
    width: string
    lines: string[]
  }>
}

// ─── 10. USX: Authoring Workbench (Bangle + uKnowledge) Recipe ────
export interface CitationSourceItem {
  id: string
  title: string
  author?: string
  url?: string
  siteName?: string
  accessDate?: string
  publicationDate?: string
  note?: string
  provenanceType: 'web' | 'paper' | 'local_file' | 'git_commit'
}

export interface AuthoringWorkbenchRecipe extends BaseRecipe {
  recipe: 'authoring-workbench'
  paradigm: 'usx'
  document: {
    id: string
    title: string
    frontmatter: Record<string, string | number | boolean>
    content: string
  }
  citations: CitationSourceItem[]
  activeCitationFormat?: 'APA' | 'MLA' | 'Chicago' | 'Markdown' | 'uKnowledge'
  toolbarFeatures: string[]
}

export type AnyRecipe =
  | TaskListRecipe
  | ProseDocumentRecipe
  | CardMatrixRecipe
  | SettingsFormRecipe
  | StoryRecipe
  | SystemPageRecipe
  | AlertsRecipe
  | TeletextRecipe
  | TerminalRecipe
  | AuthoringWorkbenchRecipe
