<script setup lang="ts">
import { ref, computed } from 'vue'
import { applyPreviewFixture } from '../../recipes/previewFixture'
import UIcon from '../../skills/atoms/UIcon.vue'
import {
  SAMPLE_TASK_LIST,
  SAMPLE_PROSE_DOCUMENT,
  SAMPLE_CARD_MATRIX,
  SAMPLE_SETTINGS_FORM,
  SAMPLE_STORY_FORM,
  SAMPLE_SYSTEM_PAGE,
  SAMPLE_ALERTS_SUITE,
  SAMPLE_TELETEXT,
  SAMPLE_TERMINAL,
  SAMPLE_AUTHORING_WORKBENCH,
  type AnyRecipe,
} from '../../recipes/recipes'

import TaskListRecipeView from '../../recipes/components/TaskListRecipeView.vue'
import ProseDocumentRecipeView from '../../recipes/components/ProseDocumentRecipeView.vue'
import CardMatrixRecipeView from '../../recipes/components/CardMatrixRecipeView.vue'
import SettingsFormRecipeView from '../../recipes/components/SettingsFormRecipeView.vue'
import StoryRecipeView from '../../recipes/components/StoryRecipeView.vue'
import SystemPageRecipeView from '../../recipes/components/SystemPageRecipeView.vue'
import AlertsRecipeView from '../../recipes/components/AlertsRecipeView.vue'
import TeletextRecipeView from '../../recipes/components/TeletextRecipeView.vue'
import TerminalRecipeView from '../../recipes/components/TerminalRecipeView.vue'
import AuthoringRecipeView from '../../recipes/components/AuthoringRecipeView.vue'

const props = defineProps<{ lane: 'usx' | 'gridcore'; previewRecipe?: string; fixture?: string }>()
const selectedLane = computed(() => props.lane)

// Active recipe keys per lane
const selectedUsxRecipe = ref<string>('task-list')
const selectedGridcoreRecipe = ref<string>('teletext-mode7')

// Active recipe key getter/setter depending on lane
const selectedRecipeKey = computed({
  get() {
    const key = props.previewRecipe
    if (key && Object.hasOwn(allRecipes, key) && allRecipes[key]?.paradigm === selectedLane.value) {
      return key
    }
    return selectedLane.value === 'usx' ? selectedUsxRecipe.value : selectedGridcoreRecipe.value
  },
  set(val: string) {
    if (selectedLane.value === 'usx') {
      selectedUsxRecipe.value = val
    } else {
      selectedGridcoreRecipe.value = val
    }
  },
})

const allRecipes: Record<string, AnyRecipe> = {
  'task-list': SAMPLE_TASK_LIST,
  'authoring-workbench': SAMPLE_AUTHORING_WORKBENCH,
  'prose-document': SAMPLE_PROSE_DOCUMENT,
  'card-matrix': SAMPLE_CARD_MATRIX,
  'settings-form': SAMPLE_SETTINGS_FORM,
  'story-form': SAMPLE_STORY_FORM,
  'system-page': SAMPLE_SYSTEM_PAGE,
  'alerts-suite': SAMPLE_ALERTS_SUITE,
  'teletext-mode7': SAMPLE_TELETEXT,
  'terminal-ansi': SAMPLE_TERMINAL,
}

const currentRecipe = computed(() => {
  const recipe = allRecipes[selectedRecipeKey.value]
  return recipe && applyPreviewFixture(recipe, props.fixture)
})
</script>

<template>
  <header v-if="!previewRecipe" class="gallery-topbar">
    <h3 class="gallery-title">Recipe Gallery</h3>
    <p class="gallery-subtitle">{{ selectedLane === 'usx' ? 'Preview USX surface layouts.' : 'Preview GridCore character layouts.' }}</p>
  </header>

  <nav v-if="!previewRecipe && selectedLane === 'usx'" class="recipe-nav-tabs" aria-label="Prose recipes">
    <button
      type="button"
      class="usx-btn recipe-tab-btn"
      :aria-pressed="selectedRecipeKey === 'task-list'"
      @click="selectedRecipeKey = 'task-list'"
    >
      <UIcon name="checklist" />
      <span>Task List</span>
    </button>
    <button
      type="button"
      class="usx-btn recipe-tab-btn"
      :aria-pressed="selectedRecipeKey === 'authoring-workbench'"
      @click="selectedRecipeKey = 'authoring-workbench'"
    >
      <UIcon name="history_edu" />
      <span>Authoring Workbench</span>
    </button>
    <button
      type="button"
      class="usx-btn recipe-tab-btn"
      :aria-pressed="selectedRecipeKey === 'prose-document'"
      @click="selectedRecipeKey = 'prose-document'"
    >
      <UIcon name="article" />
      <span>Prose Document</span>
    </button>
    <button
      type="button"
      class="usx-btn recipe-tab-btn"
      :aria-pressed="selectedRecipeKey === 'card-matrix'"
      @click="selectedRecipeKey = 'card-matrix'"
    >
      <UIcon name="grid_view" />
      <span>Card Matrix</span>
    </button>
    <button
      type="button"
      class="usx-btn recipe-tab-btn"
      :aria-pressed="selectedRecipeKey === 'settings-form'"
      @click="selectedRecipeKey = 'settings-form'"
    >
      <UIcon name="tune" />
      <span>Settings Form</span>
    </button>
    <button
      type="button"
      class="usx-btn recipe-tab-btn"
      :aria-pressed="selectedRecipeKey === 'system-page'"
      @click="selectedRecipeKey = 'system-page'"
    >
      <UIcon name="search_off" />
      <span>System Page</span>
    </button>

    <button
      type="button"
      class="usx-btn recipe-tab-btn"
      :aria-pressed="selectedRecipeKey === 'story-form'"
      @click="selectedRecipeKey = 'story-form'"
    >
      <UIcon name="dynamic_form" />
      <span>Story Form</span>
    </button>
    <button
      type="button"
      class="usx-btn recipe-tab-btn"
      :aria-pressed="selectedRecipeKey === 'alerts-suite'"
      @click="selectedRecipeKey = 'alerts-suite'"
    >
      <UIcon name="notifications_active" />
      <span>Alerts & Notifications</span>
    </button>
  </nav>

  <nav v-else-if="!previewRecipe" class="recipe-nav-tabs recipe-nav-tabs--grid" aria-label="Grid recipes">
    <button
      type="button"
      class="usx-btn recipe-tab-btn"
      :aria-pressed="selectedRecipeKey === 'teletext-mode7'"
      @click="selectedRecipeKey = 'teletext-mode7'"
    >
      <UIcon name="tv" />
      <span>Teletext</span>
    </button>
    <button
      type="button"
      class="usx-btn recipe-tab-btn"
      :aria-pressed="selectedRecipeKey === 'terminal-ansi'"
      @click="selectedRecipeKey = 'terminal-ansi'"
    >
      <UIcon name="terminal" />
      <span>Terminal</span>
    </button>
  </nav>

  <div class="gallery-stage">
    <div
      class="viewport-frame"
      :class="selectedLane === 'usx' ? 'prose-lane' : 'gridcore-lane'"
    >
        <!-- USX Recipe Components -->
      <template v-if="selectedLane === 'usx'">
        <TaskListRecipeView
          v-if="selectedRecipeKey === 'task-list'"
          :recipe="currentRecipe as any"
        />
        <AuthoringRecipeView
          v-else-if="selectedRecipeKey === 'authoring-workbench'"
          :recipe="currentRecipe as any"
        />
        <ProseDocumentRecipeView
          v-else-if="selectedRecipeKey === 'prose-document'"
          :recipe="currentRecipe as any"
        />
        <CardMatrixRecipeView
          v-else-if="selectedRecipeKey === 'card-matrix'"
          :recipe="currentRecipe as any"
        />
        <SettingsFormRecipeView
          v-else-if="selectedRecipeKey === 'settings-form'"
          :recipe="currentRecipe as any"
        />
        <StoryRecipeView
          v-else-if="selectedRecipeKey === 'story-form'"
          :recipe="currentRecipe as any"
        />
        <SystemPageRecipeView
          v-else-if="selectedRecipeKey === 'system-page'"
          :recipe="currentRecipe as any"
        />
        <AlertsRecipeView
          v-else-if="selectedRecipeKey === 'alerts-suite'"
          :recipe="currentRecipe as any"
        />
      </template>

      <!-- GridCore Recipe Components -->
      <template v-else>
        <TeletextRecipeView
          v-if="selectedRecipeKey === 'teletext-mode7'"
          :recipe="currentRecipe as any"
        />
        <TerminalRecipeView
          v-else-if="selectedRecipeKey === 'terminal-ansi'"
          :recipe="currentRecipe as any"
        />
      </template>
    </div>
  </div>
</template>

<style scoped>
/* GridCore lane root container */
.gridcore-lane {
  --usx-color-background: #0f1115;
  --usx-color-surface: #16181d;
  --usx-color-surface-container: var(--usx-color-surface);
  --usx-color-surface-container-high: #282a30;
  --usx-color-on-surface-variant: var(--usx-color-on-surface-muted);
  --usx-color-primary: #00ff66;
  --usx-color-outline-variant: color-mix(in srgb, var(--usx-color-on-surface) 12%, transparent);
}

.gallery-topbar {
  display: grid;
  min-width: 0;
  gap: var(--usx-spacing-xs);
  margin: 0;
  padding-block: var(--usx-spacing-sm);
}

.gallery-title,
.gallery-subtitle {
  margin: 0;
}

.gallery-subtitle {
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface-muted);
}

.recipe-nav-tabs {
  display: flex;
  flex-shrink: 0;
  justify-content: flex-start;
  align-items: center;
  gap: var(--usx-spacing-xs);
  margin: 0;
  padding: 0;
  overflow-x: auto;
  scrollbar-width: thin;
}

.recipe-nav-tabs .usx-btn.recipe-tab-btn {
  flex: 0 0 auto;
  width: auto;
  min-height: var(--usx-touch-min-sm);
  margin: 0;
  padding: 0 var(--usx-spacing-sm);
}

.recipe-tab-btn {
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
  padding: 0.35rem 0.65rem;
  border-radius: 6px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--usx-color-on-surface-muted);
  font-size: 0.8rem;
  cursor: pointer;
  white-space: nowrap;
  transition: all 0.15s ease;
}

.recipe-tab-btn:hover {
  background: var(--usx-color-surface-hover);
  color: var(--usx-color-on-surface);
}

.recipe-tab-btn[aria-pressed="true"] {
  color: var(--usx-color-primary);
}

.recipe-nav-tabs--grid {
  justify-content: center;
  gap: var(--usx-spacing-sm);
}

.recipe-nav-tabs--grid .usx-btn.recipe-tab-btn {
  justify-content: center;
  min-width: 6rem;
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-sm);
  background: var(--usx-color-surface);
  color: var(--usx-color-on-surface);
}

.recipe-nav-tabs--grid .usx-btn.recipe-tab-btn:hover,
.recipe-nav-tabs--grid .usx-btn.recipe-tab-btn[aria-pressed="true"] {
  background: var(--usx-color-surface-hover);
}

.recipe-nav-tabs--grid .usx-btn.recipe-tab-btn[aria-pressed="true"] {
  color: var(--usx-color-primary);
}

.recipe-nav-tabs .usx-btn.recipe-tab-btn:focus {
  outline: none;
  box-shadow: none;
}

.recipe-nav-tabs .usx-btn.recipe-tab-btn:focus-visible {
  outline: var(--usx-border-width) dashed var(--usx-color-on-surface);
  outline-offset: calc(-1 * var(--usx-spacing-xs));
}

.recipe-tab-btn .material-symbols-outlined {
  font-size: 18px;
}

/* Inspection Stage */
.gallery-topbar,
.recipe-nav-tabs {
  flex-shrink: 0;
}

.gallery-stage {
  flex: 1 0 auto;
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  align-items: flex-start;
  gap: var(--usx-spacing-md);
  position: relative;
  padding: 0;
  box-sizing: border-box;
}

.prose-lane {
  font-family: var(--usx-font-family-sans);
  font-size: var(--usx-font-size-sm);
  line-height: var(--usx-line-height-normal);
}

.viewport-frame {
  width: 100%;
  min-width: 0;
  color: var(--usx-color-on-surface);
}
</style>
