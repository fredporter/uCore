// @vitest-environment jsdom
import { shallowMount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { expect, it, vi } from 'vitest';
import { useWorkflowStore, type WorkflowRun } from '../../../stores/workflow';
import WorkflowQueuePanel from './WorkflowQueuePanel.vue';

it('shows persisted runs by status with their existing resume actions and evidence', async () => {
  const pinia = createPinia();
  setActivePinia(pinia);
  const store = useWorkflowStore();
  vi.spyOn(store, 'fetchWorkflowRuns').mockResolvedValue();
  vi.spyOn(store, 'fetchSchedules').mockResolvedValue();
  const resume = vi.spyOn(store, 'resumeRun').mockResolvedValue(true);
  const run = (status: string): WorkflowRun => ({
    run_id: status, workflow_id: 'archive', workflow_name: `Archive ${status}`,
    started_at: '', finished_at: '', status, steps: [],
  });
  store.workflowRuns = [
    run('queued'), run('running'), run('completed'),
    { ...run('interrupted'), steps: [{ index: 0, type: 'vault', skill_id: 'vault', success: false, error: 'Disk unavailable', result: { receipt_id: 'receipt-1' } }] },
  ];
  const wrapper = shallowMount(WorkflowQueuePanel, {
    global: { plugins: [pinia], stubs: { RouterLink: true, BrowserUISurface: { template: '<div />', methods: { refreshQueue() {} } } } },
  });
  expect(wrapper.get('[aria-label="Ready"]').text()).toContain('Archive queued');
  expect(wrapper.get('[aria-label="Running"]').text()).toContain('Archive running');
  const interrupted = wrapper.get('[aria-label="Needs attention"]');
  expect(interrupted.text()).toContain('Disk unavailable');
  expect(interrupted.text()).toContain('receipt-1');
  expect(wrapper.get('[aria-label="Completed"]').text()).toContain('Archive completed');
  await interrupted.get('button').trigger('click');
  expect(resume).toHaveBeenCalledOnce();
  expect(resume).toHaveBeenCalledWith('interrupted');
});

it('shows unified background jobs by bucket with source and mission IDs, read-only', async () => {
  const pinia = createPinia();
  setActivePinia(pinia);
  const store = useWorkflowStore();
  vi.spyOn(store, 'fetchWorkflowRuns').mockResolvedValue();
  vi.spyOn(store, 'fetchQueue').mockResolvedValue();
  vi.spyOn(store, 'fetchSchedules').mockResolvedValue();
  const base = {
    mission_id: null, progress_pct: null, error: null, attempts: null,
    retry_safe: false, auto_retry: false, next_retry_at: null,
    result_ref: null, created_at: null, started_at: null,
    updated_at: '2026-01-01T00:00:00Z', completed_at: null, detail_url: null,
  };
  store.queueReceipts = [
    { ...base, kind: 'model-download', source_id: 'md-1', title: 'Download m:1b', raw_state: 'queued', bucket: 'queued', mission_id: 'mission-1', auto_retry: true, attempts: 1 },
    { ...base, kind: 'research', source_id: 'job-1', title: 'https://example.com', raw_state: 'scraping', bucket: 'executing', progress_pct: 10 },
    { ...base, kind: 'sync', source_id: 'backup', title: 'backup', raw_state: 'held-uncertain', bucket: 'blocked', error: 'executor lost' },
  ];
  store.tasks = [
    { id: 'task-1', title: 'Planned task', status: 'todo', priority: 'medium', board: 'inbox', tags: [], description: '', mission: 'mission-1' } as never,
  ];
  store.activeMissionId = 'mission-1';
  const wrapper = shallowMount(WorkflowQueuePanel, {
    global: { plugins: [pinia], stubs: { RouterLink: true, BrowserUISurface: { template: '<div />', methods: { refreshQueue() {} } } } },
  });
  const jobs = wrapper.get('[aria-label="Background jobs"]');
  // Queued (Ready) is distinct from executing jobs.
  expect(jobs.get('[aria-label="Queued"]').text()).toContain('Download m:1b');
  expect(jobs.get('[aria-label="Queued"]').text()).toContain('md-1');
  expect(jobs.get('[aria-label="Queued"]').text()).toContain('mission-1');
  expect(jobs.get('[aria-label="Queued"]').text()).toContain('Retries automatically');
  expect(jobs.get('[aria-label="Executing"]').text()).toContain('https://example.com');
  expect(jobs.get('[aria-label="Needs attention"]').text()).toContain('executor lost');
  // Mutating actions remain in the per-source panels: no buttons in the jobs section.
  expect(jobs.findAll('button')).toHaveLength(0);
});

it('renders roundtable receipts and resolves mission titles for the badge', async () => {
  const pinia = createPinia();
  setActivePinia(pinia);
  const store = useWorkflowStore();
  vi.spyOn(store, 'fetchWorkflowRuns').mockResolvedValue();
  vi.spyOn(store, 'fetchQueue').mockResolvedValue();
  vi.spyOn(store, 'fetchSchedules').mockResolvedValue();
  const base = {
    mission_id: null, progress_pct: null, error: null, attempts: null,
    retry_safe: false, auto_retry: false, next_retry_at: null,
    result_ref: null, created_at: null, started_at: null,
    updated_at: '2026-01-01T00:00:00Z', completed_at: null, detail_url: null,
  };
  store.missions = [
    { id: 'mission-1', title: 'Garden Plan', status: 'active', priority: 'medium', description: '', taskIds: [] },
  ] as never;
  store.queueReceipts = [
    { ...base, kind: 'roundtable' as const, source_id: 'rt-1', title: 'Roundtable: Plan', raw_state: 'queued', bucket: 'queued' as const, mission_id: 'mission-1' },
    { ...base, kind: 'research' as const, source_id: 'job-9', title: 'https://example.com', raw_state: 'pending', bucket: 'queued' as const, mission_id: 'mission-unknown' },
  ];
  const wrapper = shallowMount(WorkflowQueuePanel, {
    global: { plugins: [pinia], stubs: { RouterLink: true, BrowserUISurface: { template: '<div />', methods: { refreshQueue() {} } } } },
  });
  const queued = wrapper.get('[aria-label="Queued"]');
  expect(queued.text()).toContain('Roundtable: Plan');
  expect(queued.text()).toContain('roundtable');
  // Title resolved from wf.missions; unknown mission falls back to the raw ID.
  expect(queued.text()).toContain('Garden Plan');
  expect(queued.text()).toContain('mission-unknown');
});
