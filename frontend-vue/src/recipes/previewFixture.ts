import type { AnyRecipe, TaskListItem } from './recipes'

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function text(value: unknown, limit: number): value is string {
  return typeof value === 'string' && value.trim().length > 0 && value.length <= limit
}

function task(value: unknown): value is Pick<TaskListItem, 'id' | 'title' | 'status'> {
  return record(value)
    && text(value.id, 80)
    && text(value.title, 160)
    && (value.status === 'pending' || value.status === 'in_progress'
      || value.status === 'completed' || value.status === 'failed')
}

export function applyPreviewFixture(recipe: AnyRecipe, serialized?: string): AnyRecipe {
  if (!serialized || serialized.length > 4000) return recipe

  let fixture: unknown
  try {
    fixture = JSON.parse(serialized)
  } catch {
    return recipe
  }
  if (!record(fixture)) return recipe

  if (recipe.recipe === 'task-list' && text(fixture.title, 100)
    && Array.isArray(fixture.items) && fixture.items.length > 0
    && fixture.items.length <= 16 && fixture.items.every(task)
    && new Set(fixture.items.map(item => item.id)).size === fixture.items.length) {
    const items = fixture.items.map(({ id, title, status }) => ({ id, title, status }))
    return { ...recipe, title: fixture.title, items }
  }

  if (recipe.recipe === 'teletext-mode7' && Array.isArray(fixture.lines)
    && fixture.lines.length > 0 && fixture.lines.length <= 23
    && fixture.lines.every(line => typeof line === 'string'
      && /^[\x20-\x7e]*$/.test(line.replace(/\x1b\[(?:0|1|3[0-7])m/g, ''))
      && line.replace(/\x1b\[(?:0|1|3[0-7])m/g, '').length <= 40
      && line.length <= 160)) {
    return { ...recipe, lines: fixture.lines }
  }

  return recipe
}
