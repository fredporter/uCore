/**
 * @module stores/settings
 * @description Global settings — font, size, palette, light/dark.
 * Ported from useGlobalSettings.ts (React).
 */
import { defineStore } from 'pinia'
import { ref, watch } from 'vue'
import { UCORE_BASE } from '../api/base'

export type FontStyle = 'inter' | 'system' | 'mono'
export type Palette = 'default' | 'ocean' | 'forest' | 'sunset'
export type ThemeMode = 'light' | 'dark' | 'auto'

export const terminologyPacks = {
  standard: 'Standard',
  storytelling: 'Storytelling',
  plain: 'Plain language',
  technical: 'Technical',
} as const
export type TerminologyPack = keyof typeof terminologyPacks
export type ReadingFont = 'serif' | 'sans' | 'mono'
const pendingThemeKey = 'ucore.preferences.pending-theme'

function pendingTheme(value?: ThemeMode | null): ThemeMode | null {
  try {
    const storage = globalThis.localStorage
    if (value === null) storage?.removeItem(pendingThemeKey)
    else if (value !== undefined) storage?.setItem(pendingThemeKey, value)
    const stored = storage?.getItem(pendingThemeKey)
    return stored === 'light' || stored === 'dark' || stored === 'auto' ? stored : null
  } catch {
    return null
  }
}

const legacyTerminologyKey = 'ucore.document.terminology'

/** Storage can be absent (Node test runs, privacy modes); preference sync must not care. */
function readLegacyTerminology(): boolean {
  try {
    return globalThis.localStorage?.getItem(legacyTerminologyKey) === 'storytelling'
  } catch {
    return false
  }
}

function hasLegacyTerminology(): boolean {
  try {
    return globalThis.localStorage?.getItem(legacyTerminologyKey) != null
  } catch {
    return false
  }
}

function clearLegacyTerminology(): void {
  try {
    globalThis.localStorage?.removeItem(legacyTerminologyKey)
  } catch {
    /* storage unavailable: nothing to clear */
  }
}

export const useSettingsStore = defineStore('settings', () => {
  const fontStyle = ref<FontStyle>('inter')
  const fontSize = ref<number>(16)
  const terminologyPack = ref<TerminologyPack>(
    readLegacyTerminology() ? 'storytelling' : 'standard',
  )
  const readingFont = ref<ReadingFont>('serif')
  function setReadingFont(value: ReadingFont) { readingFont.value = value }
  const palette = ref<Palette>('default')
  const themeMode = ref<ThemeMode>('dark')
  const defaultModel = ref('auto')
  const advancedView = ref(false)
  const kanbanAutoStart = ref(false)
  const initialized = ref(false)
  const syncError = ref('')
  let saveQueue = Promise.resolve()
  let syncTimer: ReturnType<typeof setTimeout> | undefined

  function setFontStyle(style: FontStyle) {
    fontStyle.value = style
  }

  function setFontSize(size: number) {
    fontSize.value = Math.max(12, Math.min(24, size))
  }

  function setPalette(p: Palette) {
    palette.value = p
  }

  function setThemeMode(mode: ThemeMode) {
    pendingTheme(mode)
    themeMode.value = mode
  }

  function setDefaultModel(model: string) {
    defaultModel.value = model
  }

  function setAdvancedView(enabled: boolean) { advancedView.value = enabled }

  function setKanbanAutoStart(enabled: boolean) { kanbanAutoStart.value = enabled }

  function applyPreferences(value: Record<string, unknown>) {
    if (typeof value.terminologyPack === 'string' && Object.hasOwn(terminologyPacks, value.terminologyPack)) terminologyPack.value = value.terminologyPack as TerminologyPack
    if (value.readingFont === 'serif' || value.readingFont === 'sans' || value.readingFont === 'mono') readingFont.value = value.readingFont
    if (typeof value.advancedView === 'boolean') advancedView.value = value.advancedView
    if (typeof value.kanbanAutoStart === 'boolean') kanbanAutoStart.value = value.kanbanAutoStart
    if (value.fontStyle === 'inter' || value.fontStyle === 'system' || value.fontStyle === 'mono') fontStyle.value = value.fontStyle
    if (typeof value.fontSize === 'number') setFontSize(value.fontSize)
    if (value.palette === 'default' || value.palette === 'ocean' || value.palette === 'forest' || value.palette === 'sunset') palette.value = value.palette
    if (value.themeMode === 'light' || value.themeMode === 'dark' || value.themeMode === 'auto') themeMode.value = value.themeMode
    if (typeof value.defaultModel === 'string') defaultModel.value = value.defaultModel
  }

  function snapshot() {
    return { terminologyPack: terminologyPack.value, readingFont: readingFont.value, fontStyle: fontStyle.value, fontSize: fontSize.value, palette: palette.value, themeMode: themeMode.value, defaultModel: defaultModel.value, advancedView: advancedView.value, kanbanAutoStart: kanbanAutoStart.value }
  }

  function save() {
    const requested = snapshot()
    saveQueue = saveQueue.then(() => saveSnapshot(requested))
    return saveQueue
  }

  async function saveSnapshot(requested: ReturnType<typeof snapshot>) {
    try {
      const response = await fetch(`${UCORE_BASE}/api/user/preferences`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ preferences: requested }), signal: AbortSignal.timeout(3000),
      })
      if (!response.ok) throw new Error(`Preferences returned ${response.status}`)
      if (pendingTheme() === requested.themeMode) pendingTheme(null)
      clearLegacyTerminology()
      syncError.value = ''
    } catch (exc) {
      syncError.value = exc instanceof Error ? exc.message : 'Preference sync unavailable'
    }
  }

  async function initialize() {
    const localTheme = pendingTheme()
    if (localTheme) themeMode.value = localTheme
    try {
      const response = await fetch(`${UCORE_BASE}/api/user/preferences`, { signal: AbortSignal.timeout(3000) })
      if (!response.ok) throw new Error(`Preferences returned ${response.status}`)
      const data = await response.json()
      const saved = data.preferences
      if (saved && Object.keys(saved).length) {
        const unsavedTheme = pendingTheme()
        applyPreferences(saved)
        if (unsavedTheme) {
          themeMode.value = unsavedTheme
          await save()
          return
        }
        if (saved.terminologyPack === undefined && hasLegacyTerminology()) {
          await save()
          return
        }
      } else {
        await save() // migrate the already-hydrated Pinia/localStorage state
        return
      }
      syncError.value = ''
    } catch (exc) {
      syncError.value = exc instanceof Error ? exc.message : 'Using local preferences'
    } finally {
      initialized.value = true
    }
  }

  function applyTheme() {
    const root = document.documentElement
    root.style.setProperty('--usx-font-size-base', `${fontSize.value}px`)
    root.style.setProperty('--usx-font-family-reading', `var(--usx-font-family-${readingFont.value})`)
    root.setAttribute('data-theme', themeMode.value)
    root.setAttribute('data-palette', palette.value)
    root.setAttribute('data-font', fontStyle.value)
  }

  watch([fontStyle, fontSize, palette, themeMode, readingFont], applyTheme, { immediate: true })
  watch([fontStyle, fontSize, palette, themeMode, defaultModel, advancedView, readingFont, terminologyPack, kanbanAutoStart], () => {
    if (!initialized.value) return
    clearTimeout(syncTimer)
    syncTimer = setTimeout(() => void save(), 250)
  })

  return {
    terminologyPack,
    readingFont,
    setReadingFont,
    fontStyle,
    fontSize,
    palette,
    themeMode,
    defaultModel,
    advancedView,
    setAdvancedView,
    kanbanAutoStart,
    setKanbanAutoStart,
    initialized,
    syncError,
    setFontStyle,
    setFontSize,
    setPalette,
    setThemeMode,
    setDefaultModel,
    initialize,
    save,
    applyTheme,
  }
}, {
  persist: true,
})
