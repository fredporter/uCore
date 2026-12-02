export async function openKanbanInSafari(board: string): Promise<{ message: string; running: boolean | null }> {
  const response = await fetch(`/api/engineering/kanban/open/${encodeURIComponent(board)}`, {
    method: 'POST',
    signal: AbortSignal.timeout(50000),
  });
  const payload = await response.json();
  if (!response.ok || !payload.success) {
    throw new Error(payload.message || payload.error || 'Could not open Kanban in Safari.');
  }
  return { message: payload.message, running: payload.running ?? null };
}
