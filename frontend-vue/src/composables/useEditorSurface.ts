/**
 * @module composables/useEditorSurface
 * @description Shared global editor surface state.
 * Allows EditorPanel to appear in any surface when a file is selected
 * from the FilepickerSidebar.
 */
import { ref, computed } from "vue";

export interface EditorFile {
  path: string;
  filename: string;
  content: string;
  extension: string;
  readOnly?: boolean;
  version?: string;
}

export const useEditorSurface = () => {
  const open = ref(false);
  const currentFile = ref<EditorFile | null>(null);
  const content = ref("");

  const title = computed(() => currentFile.value?.filename || "Untitled");

  function openFile(file: EditorFile) {
    currentFile.value = file;
    content.value = file.content;
    open.value = true;
  }

  function closeEditor() {
    open.value = false;
    currentFile.value = null;
    content.value = "";
  }

  function updateContent(value: string) {
    content.value = value;
    if (currentFile.value) {
      currentFile.value.content = value;
    }
  }

  // Persistence is owned by the workspace store (saveFile → PUT
  // /api/editor/files with version-conflict + offline-queue handling) and by
  // WorkflowSurface.onEditorSave; this surface only tracks the open file.
  // The former saveContent() stub had no callers and silently dropped saves.

  return {
    open,
    currentFile,
    content,
    title,
    openFile,
    closeEditor,
    updateContent,
  };
};

// Singleton instance for cross-component sharing
let singletonInstance: ReturnType<typeof useEditorSurface> | null = null;

export function getEditorSurface() {
  if (!singletonInstance) {
    singletonInstance = useEditorSurface();
  }
  return singletonInstance;
}
