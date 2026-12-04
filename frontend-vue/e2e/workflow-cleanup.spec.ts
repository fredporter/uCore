import { expect, test } from '@playwright/test';

// Intercept API requests so browser tests use only the test fixtures.
const layouts = [1280, 548, 390].flatMap(width => (['light', 'dark'] as const).map(theme => [width, theme] as const));

for (const [width, theme] of layouts) {
  test(`shared Binder navigation and Editor at ${width}px in ${theme}`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    const task = { id: 'fixture-task', title: 'Plan planting', board: 'apple-family', binder: 'garden', status: 'todo', priority: 'medium', tags: [], body: 'Keep source links', source: 'user' };
    let binderTitle = "Garden";
    let failRename = true;
    await page.route('**/api/**', async route => {
      const path = new URL(route.request().url()).pathname;
      if (!path.startsWith('/api/')) { await route.continue(); return; }
      let data: unknown = {};
      if (path === '/api/user/preferences') data = { preferences: { themeMode: theme } };
      else if (path === '/api/binder/list') data = { binders: [{ id: 'garden', title: binderTitle }] };
      else if (path === '/api/binder/garden/title' && route.request().method() === 'PATCH') {
        if (failRename) {
          failRename = false;
          await route.fulfill({ status: 503, json: { error: 'Fixture save unavailable' } });
          return;
        }
        binderTitle = route.request().postDataJSON().title;
        data = { success: true, binder: { id: 'garden', title: binderTitle } };
      }
      else if (path === '/api/workflow/tasks') data = { tasks: [task] };
      else if (path === '/api/workflow/lists') data = { boards: [{ name: 'apple-family', count: 1 }] };
      else if (path === '/api/workflows') data = { workflows: [] };
      else if (path.endsWith('/runs')) data = { runs: [] };
      else if (path === '/api/connections') data = { setup: { completed: true }, connections: [], collections: {} };
      else if (path.includes('/settings')) data = { settings: {} };
      else if (path.includes('/capabilities')) data = { ready: true, repair: [] };
      else if (path.includes('/tree')) data = { tree: [] };
      else if (path.includes('/search')) data = { results: [] };
      else if (path.includes('/workspaces')) data = { workspaces: [] };
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(data) });
    });
    await page.goto('/workflow?tab=tasks&binder=garden');
    await expect(page.getByRole('heading', { name: 'Tasks', exact: true })).toBeVisible({ timeout: 20000 });
    const finder = page.getByTitle('Finder', { exact: true });
    await finder.focus();
    await page.keyboard.press('Enter');
    const sidebar = page.locator('.app-sidebar');
    await expect(sidebar).toBeVisible();
    await sidebar.locator('.sidebar-mode').getByRole('button', { name: 'List' }).click();
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
    await sidebar.getByRole('button', { name: /Rename Binder/ }).click();
    await sidebar.getByLabel('Binder name').fill('Spring garden');
    await sidebar.getByRole('button', { name: 'Save name' }).click();
    await expect(sidebar.getByRole('alert')).toHaveText('Fixture save unavailable');
    await expect(sidebar.getByLabel('Binder name')).toHaveValue('Spring garden');
    await sidebar.getByRole('button', { name: 'Save name' }).click();
    await expect(sidebar.getByRole('button', { name: /Spring garden/ })).toBeVisible();
    await expect(page).toHaveURL(/binder=garden/);
    await page.reload();
    if (!await sidebar.isVisible()) await finder.click();
    await sidebar.locator('.sidebar-mode').getByRole('button', { name: 'List' }).click();
    await expect(sidebar.getByRole('button', { name: /Spring garden/ })).toBeVisible();
    await expect(sidebar.getByRole('button', { name: /Plan planting/ })).toBeVisible();
    await sidebar.getByRole('button', { name: /Plan planting/ }).focus();
    await page.keyboard.press('Enter');
    await expect(page).toHaveURL(/tab=editor/);
    await expect(page.locator('.app-sidebar')).toHaveCount(1);
    await expect(page.locator('.workflow-workspace-tree')).toHaveCount(0);
    await finder.click();
    await expect(sidebar).toHaveCount(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(false);
  });
}

for (const [width, theme] of layouts) {
  test(`objective leads a task into Queue at ${width}px in ${theme}`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    const missions: any[] = [], tasks: any[] = [];
    await page.route('**/api/**', async route => {
      const request = route.request(), path = new URL(request.url()).pathname;
      if (!path.startsWith('/api/')) return route.continue();
      let data: unknown = {};
      if (path === '/api/user/preferences') data = { preferences: { themeMode: theme } };
      else if (path === '/api/workflow/missions') {
        if (request.method() === 'POST') {
          const mission = { id: 'mission-fixture', title: request.postDataJSON().title, status: 'active', binder: '' };
          missions.push(mission); data = { mission };
        } else data = { missions };
      } else if (path === '/api/workflow/tasks') {
        if (request.method() === 'POST') {
          const task = { ...request.postDataJSON(), id: 'task-fixture', status: 'todo', priority: 'medium', tags: [], source: 'user' };
          tasks.push(task); data = { updated: task };
        } else data = { tasks };
      } else if (path === '/api/binder/list') data = { binders: [] };
      else if (path === '/api/workflows') data = { workflows: [] };
      else if (path.endsWith('/runs')) data = { runs: [] };
      else if (path.includes('/capabilities')) data = { ready: true, repair: [] };
      else if (path === '/api/connections') data = { setup: { completed: true }, connections: [], collections: {} };
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(data) });
    });
    await page.goto('/workflow?tab=mission-control');
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
    await page.getByLabel('Mission objective').fill('Plan a garden');
    await page.getByRole('button', { name: /Set mission/ }).click();
    await expect(page.getByRole('heading', { name: 'Plan a garden', exact: true })).toBeVisible();
    await page.reload();
    await expect(page.getByRole('heading', { name: 'Plan a garden', exact: true })).toBeVisible();
    await page.getByRole('button', { name: /Tasks/ }).click();
    page.once('dialog', dialog => dialog.accept('Choose seeds'));
    await page.getByRole('button', { name: /New Task/ }).click();
    await expect(page).toHaveURL(/tab=editor/);
    expect(tasks[0].mission).toBe('mission-fixture');
    await page.locator('.surface-tab-nav__link').filter({ hasText: 'Lists' }).click();
    await page.getByRole('navigation', { name: 'List views' }).getByRole('button', { name: 'Queue' }).click();
    await expect(page.getByRole('region', { name: 'Mission task queue' })).toContainText('Choose seeds');
    expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(false);
  });
}

// Empty, busy, error and keyboard states across the shared Workflow vocabulary.
for (const [width, theme] of layouts) {
  test(`shared Workflow states at ${width}px in ${theme}`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    const missions: any[] = [];
    let tasks: any[] = [];
    let holdApi = true;
    let release: () => void = () => {};
    const gate = new Promise<void>(resolve => { release = resolve; });
    let failTasks = false;
    await page.route('**/api/**', async route => {
      const request = route.request(), path = new URL(request.url()).pathname;
      if (!path.startsWith('/api/')) return route.continue();
      // The theme read must answer so the layout can settle; everything else
      // stays in flight until the busy state has been observed.
      if (holdApi && path !== '/api/user/preferences') await gate;
      let data: unknown = {};
      if (path === '/api/user/preferences') data = { preferences: { themeMode: theme } };
      else if (path === '/api/workflow/missions') {
        if (request.method() === 'POST') {
          const mission = { id: 'mission-fixture', title: request.postDataJSON().title, status: 'active', binder: '' };
          missions.push(mission); data = { mission };
        } else data = { missions };
      } else if (path === '/api/workflow/tasks') {
        if (failTasks) return route.fulfill({ status: 503, json: { error: 'Fixture tasks unavailable' } });
        data = { tasks };
      } else if (path === '/api/binder/list') data = { binders: [] };
      else if (path === '/api/workflows') data = { workflows: [] };
      else if (path.endsWith('/runs')) data = { runs: [] };
      else if (path.includes('/capabilities')) data = { ready: true, repair: [] };
      else if (path === '/api/connections') data = { setup: { completed: true }, connections: [], collections: {} };
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(data) });
    });

    // Busy: every read is still in flight, so the panel reports it as a state.
    await page.goto('/workflow?tab=mission-control');
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
    await expect(page.getByRole('heading', { name: 'Mission Control Dashboard' })).toBeVisible();
    await expect(page.getByText('Loading mission context…')).toBeVisible();
    holdApi = false;
    release();
    await expect(page.getByText('Loading mission context…')).toBeHidden({ timeout: 15000 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(false);

    // Keyboard: the primary control is reachable and submits without a pointer.
    const objective = page.getByLabel('Mission objective');
    await objective.focus();
    await expect(objective).toBeFocused();
    await objective.fill('Plan a garden');
    await page.keyboard.press('Enter');
    await expect(page.getByRole('heading', { name: 'Plan a garden', exact: true })).toBeVisible();

    // Error then recovery: the same shared state primitive carries the retry.
    failTasks = true;
    await page.goto('/workflow?tab=tasks');
    const error = page.locator('.wf-state--error').first();
    await expect(error).toBeVisible({ timeout: 15000 });
    await expect(error).toContainText('503');
    failTasks = false;
    await error.getByRole('button', { name: 'Retry' }).click();
    await expect(page.locator('.wf-state--error')).toHaveCount(0);
    await expect(page.getByText('No tasks match this view.')).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(false);

    // Empty queue sections and a keyboard-operated refresh.
    await page.locator('.surface-tab-nav__link').filter({ hasText: 'Lists' }).click();
    await page.getByRole('navigation', { name: 'List views' }).getByRole('button', { name: 'Queue' }).click();
    await expect(page.getByText('No workflow runs yet.')).toBeVisible();
    await expect(page.getByText('No reviewed schedules.')).toBeVisible();
    const refresh = page.getByRole('button', { name: 'Refresh queue' });
    await refresh.focus();
    await expect(refresh).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(page.getByRole('heading', { name: 'Queue', exact: true })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(false);

    // Editor empty state shares the same primitive.
    await page.locator('.surface-tab-nav__link').filter({ hasText: 'Editor' }).click();
    await expect(page.locator('.wf-editor-empty')).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(false);
  });
}

test('a promoted feed opens in Editor and appears in its mission queue', async ({ page }) => {
  const mission = { id: 'mission-fixture', title: 'Plan a garden', status: 'active', binder: 'garden' };
  const activity = { id: 42, title: 'Choose seeds', type: 'signal', source: 'fixture', content: 'Compare the seed varieties.', timestamp: '2026-11-15T00:00:00Z' };
  const task = { ...activity, id: 'feed-42', mission: mission.id, binder: mission.binder, board: 'inbox', description: activity.content, status: 'todo', tags: [] };
  let promoted = false;
  await page.route('**/api/**', async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (!path.startsWith('/api/')) return route.continue();
    let data: unknown = {};
    if (path === '/api/feed/query') data = { activities: promoted ? [] : [activity] };
    else if (path === '/api/feed/promote') {
      expect(request.postDataJSON()).toEqual({ activity_id: activity.id, binder: mission.binder, mission: mission.id });
      promoted = true;
      data = { task_id: task.id, binder: task.binder };
    } else if (path === '/api/workflow/missions') data = { missions: [mission] };
    else if (path === '/api/workflow/tasks') data = { tasks: promoted ? [task] : [] };
    else if (path === '/api/workflow/lists') data = { boards: [{ name: 'inbox' }] };
    else if (path === '/api/binder/list') data = { binders: [{ id: mission.binder, title: 'Garden' }] };
    else if (path === '/api/workflows') data = { workflows: [] };
    else if (path === '/api/workflows/runs') data = { runs: [{ run_id: 'run-fixture', workflow_name: 'Seed inventory', status: 'completed' }] };
    else if (path.includes('/capabilities')) data = { ready: true, repair: [] };
    else if (path === '/api/connections') data = { setup: { completed: true }, connections: [], collections: {} };
    await route.fulfill({ json: data });
  });
  await page.goto('/workflow?tab=feeds&binder=garden&mission=mission-fixture');
  await expect(page.getByRole('heading', { name: 'Feeds', exact: true })).toBeVisible({ timeout: 10000 });
  await page.getByRole('button', { name: 'Add to tasks', exact: true }).click();
  await page.getByRole('link', { name: 'Open task', exact: true }).click();
  await expect(page).toHaveURL(/task=feed-42/);
  await expect(page).toHaveURL(/binder=garden/);
  await expect(page).toHaveURL(/mission=mission-fixture/);
  await expect(page.getByText(activity.content, { exact: true })).toBeVisible();
  await page.locator('.surface-tab-nav__link').filter({ hasText: 'Lists' }).click();
  await page.getByRole('navigation', { name: 'List views' }).getByRole('button', { name: 'Queue' }).click();
  await expect(page.getByRole('region', { name: 'Mission task queue' })).toContainText(task.title);
  await expect(page.getByRole('region', { name: 'Workflow runs' })).toContainText('Seed inventory');
});
