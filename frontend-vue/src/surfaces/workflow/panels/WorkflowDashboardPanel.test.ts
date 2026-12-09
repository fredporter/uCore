// @vitest-environment jsdom
import { expect, it } from 'vitest';
import { shallowMount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import WorkflowDashboardPanel from './WorkflowDashboardPanel.vue';
import MissionIntake from './MissionIntake.vue';
import { useWorkflowStore } from '../../../stores/workflow';

it('continues the quick research intake in Mission Control and preserves Binder context', async () => {
  setActivePinia(createPinia());
  const wf = useWorkflowStore();
  wf.activeBinderId = 'garden';
  const wrapper = shallowMount(WorkflowDashboardPanel, { props: { quickIntake: true } });
  const intake = wrapper.getComponent(MissionIntake);
  expect(intake.props('quick')).toBe(true);
  intake.vm.$emit('continue');
  await wrapper.vm.$nextTick();
  expect(intake.props('quick')).toBe(false);
  expect(wf.activeBinderId).toBe('garden');
  wrapper.unmount();
});
