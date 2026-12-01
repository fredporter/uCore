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
